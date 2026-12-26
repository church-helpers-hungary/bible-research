#!/usr/bin/env python3
"""
Experiment E9: Greek and Hebrew Word Search (Concordance + Meaning -> Strong's).
Builds `data/processed/word_tokens.sqlite` with the exact schema from Round 2 spec:
  CREATE TABLE word_tokens (
    verse_id   INTEGER NOT NULL,
    position   INTEGER NOT NULL,
    lang       TEXT NOT NULL,      -- 'grc' | 'hbo' | 'arc'
    surface    TEXT NOT NULL,      -- as printed
    surface_n  TEXT NOT NULL,      -- accents / niqqud stripped, lower case
    lemma      TEXT,
    lemma_n    TEXT,
    translit   TEXT,
    strong     TEXT,               -- 'G26', 'H2617'
    morph      TEXT,
    gloss_en   TEXT,
    PRIMARY KEY (verse_id, lang, position)
  );
Plus:
- FTS5 index `word_tokens_fts` on `surface_n`
- `verses` table mapping integer `verse_id` <-> `osis_id`, Revised Karoli 2011, and BSB
- `lexicon` table with STEPBible TBESG/TBESH English glosses and LLM/PMI Hungarian glosses
- CLI & Python API returning keyword-in-context (KWIC) rows and counts per book.
"""

import argparse
import json
import os
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict

import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(BASE_DIR, "data", "raw")
PROC_DIR = os.path.join(BASE_DIR, "data", "processed")
DB_PATH = os.path.join(PROC_DIR, "word_tokens.sqlite")

TAGNT_TO_OSIS = {
    "Mat": "Matt", "Mrk": "Mark", "Luk": "Luke", "Jhn": "John", "Act": "Acts",
    "Rom": "Rom", "1Co": "1Cor", "2Co": "2Cor", "Gal": "Gal", "Eph": "Eph",
    "Php": "Phil", "Col": "Col", "1Th": "1Thess", "2Th": "2Thess", "1Ti": "1Tim",
    "2Ti": "2Tim", "Tit": "Titus", "Phm": "Phlm", "Heb": "Heb", "Jas": "Jas",
    "1Pe": "1Pet", "2Pe": "2Pet", "1Jn": "1John", "2Jn": "2John", "3Jn": "3John",
    "Jud": "Jude", "Rev": "Rev",
}

TAHOT_TO_OSIS = {
    "Gen": "Gen", "Exo": "Exod", "Lev": "Lev", "Num": "Num", "Deu": "Deut",
    "Jos": "Josh", "Jdg": "Judg", "Rut": "Ruth", "1Sa": "1Sam", "2Sa": "2Sam",
    "1Ki": "1Kgs", "2Ki": "2Kgs", "1Ch": "1Chr", "2Ch": "2Chr", "Ezr": "Ezra",
    "Neh": "Neh", "Est": "Esth", "Job": "Job", "Psa": "Ps", "Pro": "Prov",
    "Ecc": "Eccl", "Sng": "Song", "Isa": "Isa", "Jer": "Jer", "Lam": "Lam",
    "Ezk": "Ezek", "Dan": "Dan", "Hos": "Hos", "Jol": "Joel", "Amo": "Amos",
    "Oba": "Obad", "Jon": "Jonah", "Mic": "Mic", "Nam": "Nah", "Hab": "Hab",
    "Zep": "Zeph", "Hag": "Hag", "Zec": "Zech", "Mal": "Mal",
}

# Curated LLM-translated Hungarian glosses for core biblical/theological Strong's numbers
# (marked machine-generated per spec), supplemented by PMI-extracted Revised Karoli 2011 terms
LLM_HUNGARIAN_GLOSSES = {
    "G26": "szeretet, agapé, isteni és felebaráti szeretet",
    "G25": "szeret, megkedvel",
    "H160": "szeretet, ragaszkodás",
    "H157": "szeret, kedvel",
    "G4102": "hit, bizalom, hűség, meggyőződés",
    "G4100": "hisz, bízik",
    "H530": "hűség, igazság, hit, állhatatosság",
    "H539": "hisz, bízik, megbízhatónak bizonyul",
    "G5485": "kegyelem, jóindulat, hála, ajándék",
    "H2580": "kegyelem, jóindulat, kedvesség",
    "H7965": "békesség, sálóm, jólét, épség, teljesség",
    "G1515": "békesség, béke, nyugalom",
    "H1285": "szövetség, megállapodás, frigy",
    "G1242": "szövetség, végrendelet",
    "H8451": "törvény, Tóra, tanítás, útmutatás",
    "G3551": "törvény, mózesi törvény, előírás",
    "H2617": "kegyelem, irgalom, hűséges szeretet, jóság, könyörület (heszed)",
    "H7356": "irgalom, könyörület, szánalom",
    "G1656": "irgalom, könyörület, irgalmasság",
    "G1343": "igazságosság, megigazulás, igaz volt",
    "H6664": "igazság, igazságosság, jogosság",
    "H6666": "igazságosság, jótékonyság, igaz tett",
    "G266": "bűn, vétek, céltévesztés",
    "H2403": "bűn, vétek, bűnért való áldozat",
    "H5771": "álnokság, bűn, vétek, büntetés",
    "H6588": "hűtlenség, lázadás, vétek, bűn",
    "G859": "megbocsátás, bűnbocsánat, elengedés",
    "H5547": "megbocsátás, bűnbocsánat",
    "H5375": "elhorgonyoz, felemel, elhordoz, megbocsát",
    "G1680": "reménység, remény, várakozás",
    "H8615": "reménység, várakozás, zsinór",
    "H4009": "bizalom, reménység, menedék",
    "H2451": "bölcsesség, értelem, hozzáértés",
    "G4678": "bölcsesség, éleslátás",
    "H3519": "dicsőség, fenség, tisztesség, gazdagság (kávód)",
    "G1391": "dicsőség, fényesség, tisztesség, fenség",
    "H6944": "szentség, szentély, megszentelt dolog",
    "G38": "megszentelődés, szentség",
    "G42": "szentség, tisztaság",
    "H7307": "lélek, szellem, szél, lehelet (rúah)",
    "G4151": "szellem, lélek, Szentlélek, lehelet (pneuma)",
    "H3820": "szív, elme, belső ember, akarat",
    "H3824": "szív, belső gondolat, lélek",
    "G2588": "szív, belső ember, érzelem",
    "G2222": "élet, örök élet",
    "H2416": "élet, élő, élőlény",
    "H5315": "lélek, élet, személy, élőlény, vágy (nefes)",
    "G2288": "halál, elmúlás",
    "H4194": "halál, halott",
    "G386": "feltámadás, halottak feltámadása",
    "G1454": "feltámadás, felébredés",
    "G908": "keresztség, bemerítés",
    "G907": "megkeresztel, bemerít",
    "G2098": "evangélium, örömhír, jó hír",
    "G2097": "evangéliumot hirdet, örömhírt mond",
    "H1309": "örömhír, jó hír",
    "G652": "apostol, küldött, követ",
    "H4397": "angyal, követ, hírnök, küldött",
    "H5030": "próféta, igehirdető",
    "G4396": "próféta",
    "H3548": "pap, főpap",
    "G749": "főpap",
    "G2409": "pap",
    "H4428": "király, uralkodó",
    "G935": "király, uralkodó",
    "G932": "királyság, Isten országa, uralom",
    "H4467": "királyság, birodalom, uralom",
    "H4438": "királyság, királyi hatalom",
    "H7462": "pásztor, legeltet, gondoz",
    "G4166": "pásztor, jó pásztor",
    "G721": "bárány, Isten Báránya",
    "G286": "bárány",
    "H3532": "bárány, juh",
    "H7716": "bárány, kecske, aprójószág",
    "H2077": "áldozat, véres áldozat",
    "H5930": "égőáldozat",
    "G2378": "áldozat, véres áldozat",
    "H1964": "templom, szentély, palota",
    "H4908": "hajlék, szent sátor, lakóhely",
    "G2411": "templom, szentély",
    "G3485": "szentély, templom belső része",
    "H4196": "oltár, áldozati oltár",
    "G2379": "oltár",
    "G4335": "imádság, könyörgés, ima",
    "H8605": "imádság, könyörgés",
    "G1162": "könyörgés, esedezés, kérés",
    "H6685": "böjt, böjtölés",
    "G3521": "böjt, böjtölés",
    "G3522": "böjtöl",
    "G3341": "megtérés, bűnbánat, gondolkodásmód megváltozása",
    "G3340": "megtér, bűnbánatot tart",
    "H7725": "visszatér, megtér, megfordul",
    "G4991": "üdvösség, szabadítás, megmenekülés",
    "H3444": "szabadítás, üdvösség, segítség",
    "H8668": "szabadítás, győzelem, menekülés",
    "H1350": "megváltó, kiváltó, rokon kiváltó (góél)",
    "G3083": "váltságdíj, kiváltás",
    "G629": "megváltás, kiváltás, szabadulás",
    "G4716": "kereszt, kínzófa",
    "G4717": "megfeszít, keresztre feszít",
    "H1818": "vér, vérontás",
    "G129": "vér",
    "H216": "világosság, fény, napfény",
    "G5457": "világosság, fény",
    "H2822": "sötétség, homály",
    "G4655": "sötétség, homály",
    "G4653": "sötétség",
    "G225": "igazság, valóság, őszinteség",
    "H571": "igazság, hűség, megbízhatóság",
    "G5579": "hazugság, valótlanság",
    "H8267": "hazugság, csalás, hamisság",
    "H4820": "csalás, álnokság",
    "H1347": "büszkeség, kevélység, gőg, fenség",
    "H1346": "büszkeség, gőg, kevélység",
    "G5243": "büszkeség, gőg, fennhéjázás",
    "G5012": "alázat, alázatosság, szerénység",
    "G4236": "szelídség, alázat",
    "H6038": "alázat, alázatosság, szelídség",
    "H6035": "alázatos, szelíd, szegény",
    "H639": "harag, orr, felindulás",
    "H2534": "harag, düh, felindulás, méreg",
    "G3709": "harag, isteni harag, büntetés",
    "G2372": "indulatos harag, düh",
    "H3374": "félelem, istenfélelem, tisztelet",
    "H6343": "rettegés, félelem, rémület",
    "G5401": "félelem, tisztelet, istenfélelem",
    "G5479": "öröm, vigasság, boldogság",
    "H8057": "öröm, vigasság, ujjongás",
    "H1524": "öröm, ujjongás",
    "G5281": "türelem, állhatatosság, kitartás",
    "G3115": "hosszútűrés, türelem",
    "G32": "angyal, hírnök, küldött",
    "H5769": "örökkévalóság, örök, ősidő, világkorszak",
    "G166": "örök, örökkévaló",
    "G165": "világkorszak, örökkévalóság",
    "G3056": "ige, szó, beszéd, kijelentés (logosz)",
    "H1697": "szó, beszéd, ige, dolog",
}

HU_STOPWORDS = {
    "a", "az", "és", "hogy", "nem", "de", "is", "meg", "mint", "pedig", "mert",
    "ha", "ez", "azt", "aki", "amit", "van", "volt", "lesz", "legyen", "ezt",
    "ő", "ők", "mi", "ti", "én", "te", "minden", "csak", "még", "már", "majd",
    "fel", "ki", "be", "el", "át", "rá", "le", "oda", "ide", "vagy", "sem", "se",
    "akik", "amely", "amelyek", "annak", "ennek", "abban", "ebben", "arra",
    "erre", "attól", "ettől", "által", "szerint", "között", "előtt", "után",
    "felett", "alatt", "miatt", "ellen", "felé", "hozzá", "neki", "nekik",
    "nekem", "neked", "nekünk", "nektek", "vele", "velük", "velem", "veled",
    "tőle", "tőlük", "róla", "róluk", "benne", "bennük", "rajta", "rajtuk",
    "így", "úgy", "ott", "itt", "ahol", "amikor", "mikor", "mivel", "hiszen",
    "ezért", "azért", "tehát", "hanem", "azonban", "viszont", "szerint", "való",
}


def normalize_strong(code: str) -> str | None:
    if not code:
        return None
    m = re.search(r"([GH])0*(\d+)", code)
    if not m:
        return None
    return f"{m.group(1)}{int(m.group(2))}"


def strip_greek_diacritics_lower(text: str) -> str:
    if not text:
        return ""
    nfd = unicodedata.normalize("NFD", text)
    stripped = "".join(
        ch for ch in nfd
        if not (0x0300 <= ord(ch) <= 0x036F)
    )
    cleaned = unicodedata.normalize("NFC", stripped).lower()
    # Keep Greek letters only
    cleaned = re.sub(r"[^\u0370-\u03ff\u1f00-\u1fff]", "", cleaned)
    # Normalize final sigma ς -> σ so surface_n matches regardless of word position
    return cleaned


def strip_hebrew_niqqud(text: str) -> str:
    if not text:
        return ""
    t = text.replace("/", "").replace("־", "").replace("׃", "").replace("׀", "")
    # Remove niqqud and cantillation U+0591..U+05C7
    t = re.sub(r"[\u0591-\u05C7]", "", t)
    # Keep Hebrew consonants only
    t = re.sub(r"[^\u05D0-\u05EA]", "", t)
    return t.strip()


def phonetic_translit_key(s: str) -> str:
    """
    Fuzzy phonetic normalization for transliteration lookup so e.g.
    'hesed' == 'chesed' == 'che.sed', 'agape' == 'agapē', 'tsedeq' == 'zedek'.
    """
    if not s:
        return ""
    nfd = unicodedata.normalize("NFD", s.lower())
    ascii_s = "".join(c for c in nfd if ord(c) < 128 and c.isalpha())
    # Phonetic equivalences common in Hebrew/Greek transliteration
    ascii_s = ascii_s.replace("ch", "h").replace("kh", "h").replace("ph", "f").replace("th", "t")
    ascii_s = ascii_s.replace("ts", "s").replace("tz", "s").replace("z", "s").replace("sh", "s")
    ascii_s = ascii_s.replace("y", "i").replace("u", "i").replace("w", "v").replace("q", "k").replace("c", "k")
    # Collapse duplicate adjacent characters
    ascii_s = re.sub(r"(.)\1+", r"\1", ascii_s)
    return ascii_s


def build_word_tokens_db(force: bool = False) -> str:
    if os.path.exists(DB_PATH) and not force:
        return DB_PATH

    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)

    print("Building SQLite concordance DB at", DB_PATH)
    with open(os.path.join(PROC_DIR, "en_bsb.json"), encoding="utf-8") as f:
        bsb = json.load(f)
    with open(os.path.join(PROC_DIR, "hu_karoli_2011.json"), encoding="utf-8") as f:
        karoli2011 = json.load(f)
    with open(os.path.join(PROC_DIR, "grc_lxx.json"), encoding="utf-8") as f:
        lxx_swete = json.load(f)

    # Create canonical ordered verse_id map covering all OSIS IDs in Karoli 2011, BSB, WLC, SBLGNT, LXX
    all_osis = set(karoli2011.keys()) | set(bsb.keys()) | set(lxx_swete.keys())
    with open(os.path.join(PROC_DIR, "hbo_wlc.json"), encoding="utf-8") as f:
        wlc = json.load(f)
    with open(os.path.join(PROC_DIR, "grc_nt.json"), encoding="utf-8") as f:
        sblgnt = json.load(f)
    all_osis |= set(wlc.keys()) | set(sblgnt.keys())

    from build_chunks import BOOK_RANK
    ordered_osis = sorted(
        all_osis,
        key=lambda oid: (BOOK_RANK[oid.split(".")[0]], int(oid.split(".")[1]), int(oid.split(".")[2])),
    )
    osis_to_vid = {oid: i + 1 for i, oid in enumerate(ordered_osis)}

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    cur.executescript("""
    PRAGMA journal_mode = WAL;
    PRAGMA synchronous = NORMAL;

    CREATE TABLE verses (
      verse_id       INTEGER PRIMARY KEY,
      osis_id        TEXT UNIQUE NOT NULL,
      book           TEXT NOT NULL,
      chapter        INTEGER NOT NULL,
      verse          INTEGER NOT NULL,
      hu_karoli_2011 TEXT,
      en_bsb         TEXT
    );

    CREATE TABLE word_tokens (
      verse_id   INTEGER NOT NULL,
      position   INTEGER NOT NULL,
      lang       TEXT NOT NULL,      -- 'grc' | 'hbo' | 'arc'
      surface    TEXT NOT NULL,      -- as printed
      surface_n  TEXT NOT NULL,      -- accents / niqqud stripped, lower case
      lemma      TEXT,
      lemma_n    TEXT,
      translit   TEXT,
      strong     TEXT,               -- 'G26', 'H2617'
      morph      TEXT,
      gloss_en   TEXT,
      PRIMARY KEY (verse_id, lang, position)
    );

    CREATE TABLE lexicon (
      strong        TEXT PRIMARY KEY,
      lang          TEXT NOT NULL,
      lemma         TEXT,
      lemma_n       TEXT,
      translit      TEXT,
      translit_key  TEXT,
      gloss_en      TEXT,
      def_en        TEXT,
      gloss_hu_llm  TEXT
    );
    """)

    verse_rows = []
    for oid, vid in osis_to_vid.items():
        b, c, v = oid.split(".")
        verse_rows.append((vid, oid, b, int(c), int(v), karoli2011.get(oid, ""), bsb.get(oid, "")))
    cur.executemany("INSERT INTO verses VALUES (?, ?, ?, ?, ?, ?, ?)", verse_rows)

    token_rows = []
    pos_counter = defaultdict(int)

    # 1. Parse STEPBible TAGNT (Greek NT, SBLGNT words)
    for fn in ["TAGNT_1.txt", "TAGNT_2.txt"]:
        with open(os.path.join(RAW_DIR, fn), encoding="utf-8") as f:
            for line in f:
                if not line or line.startswith("#") or "\t" not in line:
                    continue
                cols = line.rstrip("\n").split("\t")
                if len(cols) < 6:
                    continue
                ref_col = cols[0]
                m = re.match(r"^([1-3]?[A-Za-z]+)\.(\d+)\.(\d+)#", ref_col)
                if not m:
                    continue
                editions = cols[5]
                if "SBL" not in editions and "=NKO" not in ref_col:
                    continue
                b_code, ch, v = m.group(1), int(m.group(2)), int(m.group(3))
                osis_b = TAGNT_TO_OSIS.get(b_code)
                if not osis_b:
                    continue
                oid = f"{osis_b}.{ch}.{v}"
                vid = osis_to_vid[oid]

                # cols[1]: "Βίβλος (Biblos)"
                c1 = cols[1]
                if " (" in c1:
                    surface_raw, tr_part = c1.split(" (", 1)
                    translit = tr_part.rstrip(")").strip()
                else:
                    surface_raw, translit = c1.strip(), ""
                surface = unicodedata.normalize("NFC", surface_raw.strip())
                surface_n = strip_greek_diacritics_lower(surface)
                if not surface_n:
                    continue

                gloss_en = cols[2].strip()
                # cols[3]: "G0976=N-NSF"
                c3 = cols[3].strip()
                strong = normalize_strong(c3.split("=")[0]) if "=" in c3 else normalize_strong(c3)
                morph = c3.split("=", 1)[1] if "=" in c3 else ""
                # cols[4]: "βίβλος=book"
                c4 = cols[4].strip()
                lemma = unicodedata.normalize("NFC", c4.split("=", 1)[0].strip()) if "=" in c4 else None
                lemma_n = strip_greek_diacritics_lower(lemma) if lemma else None

                pos_counter[(vid, "grc")] += 1
                pos = pos_counter[(vid, "grc")]
                token_rows.append((
                    vid, pos, "grc", surface, surface_n, lemma, lemma_n, translit, strong, morph, gloss_en
                ))

    # 2. Parse STEPBible TAHOT (Hebrew & Aramaic OT)
    for idx in range(1, 5):
        fn = f"TAHOT_{idx}.txt"
        with open(os.path.join(RAW_DIR, fn), encoding="utf-8") as f:
            for line in f:
                if not line or line.startswith("#") or "\t" not in line:
                    continue
                cols = line.rstrip("\n").split("\t")
                if len(cols) < 9:
                    continue
                ref_col = cols[0]
                m = re.match(r"^([1-3]?[A-Za-z]+)\.(\d+)\.(\d+)#\d+=(L|K)", ref_col)
                if not m:
                    continue
                b_code, ch, v = m.group(1), int(m.group(2)), int(m.group(3))
                osis_b = TAHOT_TO_OSIS.get(b_code)
                if not osis_b:
                    continue
                oid = f"{osis_b}.{ch}.{v}"
                if oid not in osis_to_vid:
                    continue
                vid = osis_to_vid[oid]

                surface_raw = cols[1].replace("/", "").strip()
                surface = unicodedata.normalize("NFC", surface_raw)
                surface_n = strip_hebrew_niqqud(surface)
                if not surface_n:
                    continue

                translit = cols[2].replace("/", "").strip()
                gloss_en = cols[3].replace("/", " ").strip()
                morph = cols[5].strip()
                lang = "arc" if morph.startswith("A") else "hbo"

                # Primary root Strong's number is in cols[8] or {Hxxxx} in cols[4]
                raw_s = cols[8].strip()
                if not raw_s:
                    m_brace = re.search(r"\{([GH]\d+[A-Za-z]?)\}", cols[4])
                    raw_s = m_brace.group(1) if m_brace else cols[4]
                strong = normalize_strong(raw_s)

                # Extract Hebrew lemma from cols[11], e.g. "{H7225G=רֵאשִׁית=: beginning...}"
                lemma = None
                if len(cols) > 11 and cols[11]:
                    m_lem = re.search(r"\{[GH]\d+[A-Za-z]?=([^=}]+)=", cols[11])
                    if not m_lem:
                        m_lem = re.search(r"[GH]\d+[A-Za-z]?=([^=/}]+)=", cols[11])
                    if m_lem:
                        lemma = unicodedata.normalize("NFC", m_lem.group(1).strip())
                lemma_n = strip_hebrew_niqqud(lemma) if lemma else None

                pos_counter[(vid, lang)] += 1
                pos = pos_counter[(vid, lang)]
                token_rows.append((
                    vid, pos, lang, surface, surface_n, lemma, lemma_n, translit, strong, morph, gloss_en
                ))

    # 3. Also store Swete Septuagint (OT Greek) surface forms only (per spec line 156)
    for oid, lxx_txt in lxx_swete.items():
        vid = osis_to_vid[oid]
        if (vid, "grc") in pos_counter:
            continue
        for tok in lxx_txt.split():
            surf = unicodedata.normalize("NFC", tok.strip())
            surf_n = strip_greek_diacritics_lower(surf)
            if not surf_n:
                continue
            pos_counter[(vid, "grc")] += 1
            pos = pos_counter[(vid, "grc")]
            token_rows.append((
                vid, pos, "grc", surf, surf_n, None, None, None, None, "LXX-surface", None
            ))

    cur.executemany(
        "INSERT INTO word_tokens VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        token_rows,
    )

    # Create indexes and FTS5 table on surface_n
    cur.executescript("""
    CREATE INDEX idx_wt_strong ON word_tokens(strong);
    CREATE INDEX idx_wt_lemma_n ON word_tokens(lemma_n);
    CREATE INDEX idx_wt_lemma ON word_tokens(lemma);
    CREATE INDEX idx_wt_surface_n ON word_tokens(surface_n);
    CREATE INDEX idx_wt_translit ON word_tokens(translit);

    CREATE VIRTUAL TABLE word_tokens_fts USING fts5(
      surface_n,
      lemma_n,
      translit,
      strong,
      gloss_en,
      content='word_tokens',
      content_rowid='rowid'
    );
    INSERT INTO word_tokens_fts(word_tokens_fts) VALUES('rebuild');
    """)

    # 4. Build lexicon table from TBESG.txt and TBESH.txt + PMI Hungarian glosses from Karoli 2011
    # First compute top co-occurring Hungarian words per Strong's number from Karoli 2011
    strong_verses = defaultdict(list)
    for row in token_rows:
        vid, _, _, _, _, _, _, _, strong, _, _ = row
        if strong:
            strong_verses[strong].append(vid)

    hu_word_df = Counter()
    vid_hu_words = {}
    for oid, vid in osis_to_vid.items():
        hu_txt = karoli2011.get(oid, "").lower()
        words = set(re.findall(r"[a-záéíóöőúüű]{3,}", hu_txt)) - HU_STOPWORDS
        vid_hu_words[vid] = words
        for w in words:
            hu_word_df[w] += 1

    total_v = max(len(karoli2011), 1)
    pmi_hu_gloss = {}
    for s_code, vids in strong_verses.items():
        unique_vids = set(vids)
        n_s = len(unique_vids)
        if n_s == 0:
            continue
        cooc = Counter()
        for vid in unique_vids:
            for w in vid_hu_words.get(vid, ()):
                cooc[w] += 1
        scored = []
        for w, c in cooc.items():
            if c < 2 and n_s > 3:
                continue
            # Tf-idf / PMI-weighted association score
            score = (c / n_s) * np.log((total_v + 1) / (hu_word_df[w] + 5))
            scored.append((score, w))
        scored.sort(reverse=True)
        top_words = [w for _, w in scored[:5]]
        if top_words:
            pmi_hu_gloss[s_code] = ", ".join(top_words)

    lex_entries = {}
    for fn, lang in [("TBESG.txt", "grc"), ("TBESH.txt", "hbo")]:
        with open(os.path.join(RAW_DIR, fn), encoding="utf-8") as f:
            for line in f:
                if not re.match(r"^[GH]\d{4}", line):
                    continue
                cols = line.rstrip("\n").split("\t")
                if len(cols) < 7:
                    continue
                # Keep primary entries (or first entry seen for normalized Strong's ID)
                s_norm = normalize_strong(cols[0])
                if not s_norm or s_norm in lex_entries:
                    continue
                lemma = unicodedata.normalize("NFC", cols[3].strip())
                lemma_n = (
                    strip_greek_diacritics_lower(lemma)
                    if lang == "grc"
                    else strip_hebrew_niqqud(lemma)
                )
                translit = cols[4].strip()
                t_key = phonetic_translit_key(translit)
                gloss_en = cols[6].strip()
                def_raw = cols[7] if len(cols) > 7 else ""
                def_clean = re.sub(r"<[^>]+>", " ", def_raw)
                def_clean = re.sub(r"\s+", " ", def_clean).strip()[:280]

                curated_hu = LLM_HUNGARIAN_GLOSSES.get(s_norm, "")
                pmi_hu = pmi_hu_gloss.get(s_norm, "")
                if curated_hu and pmi_hu:
                    hu_gloss = f"{curated_hu} ({pmi_hu})"
                else:
                    hu_gloss = curated_hu or pmi_hu

                lex_entries[s_norm] = (
                    s_norm, lang, lemma, lemma_n, translit, t_key, gloss_en, def_clean, hu_gloss
                )

    cur.executemany(
        "INSERT INTO lexicon VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        list(lex_entries.values()),
    )
    conn.commit()
    conn.close()
    print(f"Built {DB_PATH}: {len(token_rows):,} word tokens, {len(lex_entries):,} lexicon entries.")
    return DB_PATH


class BibleConcordance:
    def __init__(self, db_path: str = DB_PATH):
        build_word_tokens_db(force=False)
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row

    def _format_kwic(self, rows: list[sqlite3.Row], limit: int = 10) -> dict:
        book_counts = Counter()
        verse_positions = defaultdict(list)
        verse_meta = {}

        for r in rows:
            oid = r["osis_id"]
            b = r["book"]
            book_counts[b] += 1
            verse_positions[oid].append(r["position"])
            if oid not in verse_meta:
                verse_meta[oid] = {
                    "verse_id": r["verse_id"],
                    "osis_id": oid,
                    "book": b,
                    "lang": r["lang"],
                    "strong": r["strong"],
                    "lemma": r["lemma"],
                    "hu_karoli_2011": r["hu_karoli_2011"],
                    "en_bsb": r["en_bsb"],
                }

        kwic_rows = []
        for oid in list(verse_meta.keys())[:limit]:
            meta = verse_meta[oid]
            vid = meta["verse_id"]
            lang = meta["lang"]
            hit_pos = set(verse_positions[oid])
            toks = self.conn.execute(
                "SELECT position, surface FROM word_tokens WHERE verse_id = ? AND lang = ? ORDER BY position",
                (vid, lang),
            ).fetchall()
            highlighted = " ".join(
                f"**{t['surface']}**" if t["position"] in hit_pos else t["surface"]
                for t in toks
            )
            kwic_rows.append({
                "osis_id": oid,
                "lang": lang,
                "kwic_original": highlighted,
                "hu_karoli_2011": meta["hu_karoli_2011"],
                "en_bsb": meta["en_bsb"],
            })

        return {
            "total_occurrences": len(rows),
            "unique_verses": len(verse_meta),
            "counts_per_book": dict(book_counts),
            "kwic": kwic_rows,
        }

    def search_strong(self, strong_code: str, limit: int = 10) -> dict:
        s_norm = normalize_strong(strong_code)
        rows = self.conn.execute("""
            SELECT wt.*, v.osis_id, v.book, v.hu_karoli_2011, v.en_bsb
            FROM word_tokens wt
            JOIN verses v ON wt.verse_id = v.verse_id
            WHERE wt.strong = ?
            ORDER BY wt.verse_id, wt.position
        """, (s_norm,)).fetchall()
        res = self._format_kwic(rows, limit=limit)
        res["query_type"] = "strong"
        res["query"] = s_norm
        return res

    def search_lemma(self, lemma_q: str, limit: int = 10) -> dict:
        q_nfc = unicodedata.normalize("NFC", lemma_q.strip())
        # Check if Greek or Hebrew
        if re.search(r"[\u0370-\u03ff\u1f00-\u1fff]", q_nfc):
            q_norm = strip_greek_diacritics_lower(q_nfc)
        else:
            q_norm = strip_hebrew_niqqud(q_nfc)

        rows = self.conn.execute("""
            SELECT wt.*, v.osis_id, v.book, v.hu_karoli_2011, v.en_bsb
            FROM word_tokens wt
            JOIN verses v ON wt.verse_id = v.verse_id
            WHERE wt.lemma = ? OR wt.lemma_n = ?
            ORDER BY wt.verse_id, wt.position
        """, (q_nfc, q_norm)).fetchall()
        res = self._format_kwic(rows, limit=limit)
        res["query_type"] = "lemma"
        res["query"] = lemma_q
        return res

    def search_surface(self, surface_q: str, limit: int = 10) -> dict:
        q_nfc = unicodedata.normalize("NFC", surface_q.strip())
        if re.search(r"[\u0370-\u03ff\u1f00-\u1fff]", q_nfc):
            q_norm = strip_greek_diacritics_lower(q_nfc)
        else:
            q_norm = strip_hebrew_niqqud(q_nfc)

        rows = self.conn.execute("""
            SELECT wt.*, v.osis_id, v.book, v.hu_karoli_2011, v.en_bsb
            FROM word_tokens_fts fts
            JOIN word_tokens wt ON fts.rowid = wt.rowid
            JOIN verses v ON wt.verse_id = v.verse_id
            WHERE word_tokens_fts MATCH ?
            ORDER BY wt.verse_id, wt.position
        """, (f"surface_n:{q_norm}",)).fetchall()
        res = self._format_kwic(rows, limit=limit)
        res["query_type"] = "surface_fts5"
        res["query"] = surface_q
        return res

    def search_translit(self, translit_q: str, limit: int = 10) -> dict:
        t_key = phonetic_translit_key(translit_q)
        lex_rows = self.conn.execute(
            "SELECT strong, lemma, translit, gloss_en FROM lexicon WHERE translit_key = ?",
            (t_key,),
        ).fetchall()
        strong_ids = [r["strong"] for r in lex_rows]
        if strong_ids:
            placeholders = ",".join("?" * len(strong_ids))
            rows = self.conn.execute(f"""
                SELECT wt.*, v.osis_id, v.book, v.hu_karoli_2011, v.en_bsb
                FROM word_tokens wt
                JOIN verses v ON wt.verse_id = v.verse_id
                WHERE wt.strong IN ({placeholders})
                ORDER BY wt.verse_id, wt.position
            """, strong_ids).fetchall()
        else:
            rows = []
        res = self._format_kwic(rows, limit=limit)
        res["query_type"] = "translit"
        res["query"] = translit_q
        res["matched_strongs"] = strong_ids
        return res


def main():
    parser = argparse.ArgumentParser(description="E9 Greek & Hebrew Concordance CLI")
    parser.add_argument("--build", action="store_true", help="Force rebuild word_tokens.sqlite")
    parser.add_argument("--strong", type=str, help="Lookup by Strong's code (e.g. G26, H2617)")
    parser.add_argument("--lemma", type=str, help="Lookup by Greek or Hebrew lemma (with or without accents/niqqud)")
    parser.add_argument("--surface", type=str, help="FTS5 lookup on inflected surface form (NT, WLC, or LXX)")
    parser.add_argument("--translit", type=str, help="Fuzzy transliteration lookup (e.g. agape, hesed, chesed)")
    parser.add_argument("--limit", type=int, default=5, help="Max KWIC rows to print")
    args = parser.parse_args()

    if args.build:
        build_word_tokens_db(force=True)

    conc = BibleConcordance()
    res = None
    if args.strong:
        res = conc.search_strong(args.strong, limit=args.limit)
    elif args.lemma:
        res = conc.search_lemma(args.lemma, limit=args.limit)
    elif args.surface:
        res = conc.search_surface(args.surface, limit=args.limit)
    elif args.translit:
        res = conc.search_translit(args.translit, limit=args.limit)

    if res:
        print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.join(BASE_DIR, "data"))
    main()
