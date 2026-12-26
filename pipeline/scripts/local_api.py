#!/usr/bin/env python3
"""Local Bible research API (v2) - the development stand-in for the planned Cloudflare Worker.

Data sources, all real:
- `pipeline/v2db/out/bible_v2_int_compact.sqlite`  verses, original-language tokens, lexicon, word alignments
- Qdrant Cloud collection `bible_bge_m3_1024`  verse / window / pericope vectors
- Cloudflare Workers AI `@cf/baai/bge-m3`  query embedding

Every number it returns is read from those sources or measured in this process. When a source is
unavailable the request fails with an error; nothing is substituted.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "v2db" / "out" / "bible_v2_int_compact.sqlite"
if os.environ.get("DB_PATH"):                    # dev-only: e.g. the D1-shaped mirror for parity runs
    DB_PATH = Path(os.environ["DB_PATH"])
PORT = int(os.environ.get("PORT", "8787"))      # PORT=8788 python3 pipeline/scripts/local_api.py runs a second copy
# Dev-only strict allowlist, same rules and messages as the Rust Worker (PLAN_v2_port.md §8, deviation 6),
# e.g. V2_TRANSLATIONS=karoli1908,rk2011,kjv,bsb,sblgnt,wlc. Unset = the original lenient behaviour.
V2_TRANSLATIONS = [t.strip() for t in os.environ.get("V2_TRANSLATIONS", "").split(",") if t.strip()]


class BadRequest(Exception):
    """Answered as 400 {"error": message} (only raised when V2_TRANSLATIONS is set)."""


def request_translation(raw_query: str) -> str:
    """The `translation` query parameter: absent -> rk2011; with V2_TRANSLATIONS set, a value that is
    empty, unknown or not in the list is a 400."""
    if not V2_TRANSLATIONS:
        return parse_qs(raw_query).get("translation", ["rk2011"])[0].lower()
    vals = parse_qs(raw_query, keep_blank_values=True).get("translation")
    if vals is None:
        return "rk2011"
    t = vals[0].lower()
    if t not in V2_TRANSLATIONS:
        raise BadRequest(f"Ismeretlen vagy nem elérhető fordítás: {t}. Elérhető: {', '.join(V2_TRANSLATIONS)}")
    return t


def _reject_constant(name):
    raise ValueError(name)


def strict_search_body(body_bytes: bytes) -> dict:
    """POST /v2/search body checks (V2_TRANSLATIONS set): JSON object, string q, lang hu|en, numeric
    finite non-negative fusion weights. Returns the parsed body."""
    bad_body = "Érvénytelen kérés: a törzs nem érvényes JSON objektum."
    try:
        body = json.loads(body_bytes.decode("utf-8"), parse_constant=_reject_constant) if body_bytes else {}
    except (ValueError, UnicodeDecodeError):
        raise BadRequest(bad_body)
    if not isinstance(body, dict):
        raise BadRequest(bad_body)
    q = body.get("q")
    if q is not None and not isinstance(q, str):
        raise BadRequest("Érvénytelen kérés: a q mezőnek szövegnek kell lennie.")
    lang = body.get("lang")
    if lang is not None and lang not in ("hu", "en"):
        shown = lang if isinstance(lang, str) else json.dumps(lang, ensure_ascii=False)
        raise BadRequest(f"Ismeretlen nyelv: {shown}. Elérhető: hu, en")
    fusion = body.get("fusion")
    if fusion is not None and not isinstance(fusion, dict):
        raise BadRequest("Érvénytelen kérés: a fusion mezőnek objektumnak kell lennie.")
    for key in ("verse_weight", "window_weight", "pericope_weight"):
        if fusion and key in fusion:
            w = fusion[key]
            if isinstance(w, bool) or not isinstance(w, (int, float)) or w != w or w in (float("inf"), float("-inf")) or w < 0:
                raise BadRequest(f"Érvénytelen fúziós súly: {key}.")
    body["q"] = q or ""
    body["lang"] = lang or "hu"
    return body

# Connect to SQLite
if not DB_PATH.exists():
    print(f"Error: Database {DB_PATH} not found", file=sys.stderr)
    sys.exit(1)

con = sqlite3.connect(str(DB_PATH))

# Source credentials from ~/.upcloud.env if present
UPCLOUD_ENV = Path.home() / ".upcloud.env"
if UPCLOUD_ENV.exists():
    try:
        with open(UPCLOUD_ENV) as f:
            for line in f:
                line = line.strip()
                if line.startswith("export "):
                    k, v = line[7:].split("=", 1)
                    os.environ[k.strip()] = v.strip().strip('"').strip("'")
        print("Loaded UpCloud credentials from ~/.upcloud.env")
    except Exception as e:
        print(f"Notice: Could not load ~/.upcloud.env: {e}")

QDRANT_URL = os.environ.get("QDRANT_URL", "").rstrip("/")
QDRANT_API_KEY = os.environ.get("QDRANT_API_KEY", "")
QDRANT_HEADERS = {"Content-Type": "application/json"}
if QDRANT_API_KEY:
    QDRANT_HEADERS["api-key"] = QDRANT_API_KEY

_EMBED_MODEL = None
CROSS_LANG_WEIGHT = float(os.environ.get("CROSS_LANG_WEIGHT", "0.75"))   # 0 turns the other-language search off
QDRANT_LIMIT = 15                 # results asked from Qdrant per level
# How Qdrant searches the text levels. "exact" (default) scans every vector of the level: true
# cosines, same answer every time. "approx" = Qdrant's index defaults (int8-quantized HNSW);
# "ef<N>" = the index, looking further and re-scoring with the full vectors.
# Measured 2026-11-16 on the 198 questions: the approximate index gave the same top 10 as the exact
# scan for only 25 questions, and its results moved when 12,000 title points were added to the
# collection (86 of 198 lists unchanged). Exact is no slower here (~270 ms, network-bound).
_QM = os.environ.get("QDRANT_MODE", "exact")
QDRANT_SEARCH_PARAMS = ({"params": {"exact": True}} if _QM == "exact" else
                        {"params": {"hnsw_ef": int(_QM[2:]), "quantization": {"rescore": True, "oversampling": 3.0}}}
                        if _QM.startswith("ef") else {})
LAST_TIMINGS = {}                 # real timings of the last vector search, reported in "debug"
_QDRANT_SESSION = None


def qdrant_session():
    """One shared HTTP session, so the TLS connection to Qdrant Cloud is reused between searches."""
    global _QDRANT_SESSION
    if _QDRANT_SESSION is None:
        import requests
        from requests.adapters import HTTPAdapter
        _QDRANT_SESSION = requests.Session()
        _QDRANT_SESSION.mount("https://", HTTPAdapter(pool_connections=2, pool_maxsize=4))
    return _QDRANT_SESSION


WORKERS_AI_MODEL = "@cf/baai/bge-m3"
_CF_ACCOUNT_ID = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")


def workers_ai_embedding(text: str) -> list[float]:
    """Query embedding from Cloudflare Workers AI (same model the planned Worker uses).
    Checked 2026-11-11: its vectors equal the ones stored in Qdrant (cosine 1.0000 on 16 verses, hu + en)."""
    global _CF_ACCOUNT_ID
    headers = {"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"}
    sess = qdrant_session()                       # shared kept-alive HTTP session
    if not _CF_ACCOUNT_ID:                        # looked up once per process
        r = sess.get("https://api.cloudflare.com/client/v4/accounts", headers=headers, timeout=15).json()
        _CF_ACCOUNT_ID = r["result"][0]["id"]
    r = sess.post(f"https://api.cloudflare.com/client/v4/accounts/{_CF_ACCOUNT_ID}/ai/run/{WORKERS_AI_MODEL}",
                  headers=headers, json={"text": [text]}, timeout=30)
    body = r.json()
    if r.status_code != 200 or not body.get("success"):
        raise RuntimeError(f"Workers AI embedding failed ({r.status_code}): {body.get('errors')}")
    return body["result"]["data"][0]


def get_embedding(text: str) -> list[float]:
    """Workers AI when CLOUDFLARE_API_TOKEN is set. The local BGE-M3 model (2.3 GB, slow on this
    machine) is used only when there is no token, or when LOCAL_EMBED=1 is set on purpose."""
    global _EMBED_MODEL
    if os.environ.get("CLOUDFLARE_API_TOKEN") and os.environ.get("LOCAL_EMBED") != "1":
        LAST_TIMINGS["embedder"] = "Workers AI"
        return workers_ai_embedding(text)
    LAST_TIMINGS["embedder"] = "local BGE-M3"
    if _EMBED_MODEL is None:
        print("Initializing BGE-M3 model for real-time vector search...")
        from sentence_transformers import SentenceTransformer
        _EMBED_MODEL = SentenceTransformer("BAAI/bge-m3")
    vec = _EMBED_MODEL.encode(text, normalize_embeddings=True)
    return vec.tolist()


# Sermon recommendations (PLAN_sermons.md): the query vector is also searched in the sermon chunks
# (collection sermons_bge_m3_1024, loaded by pipeline/sermons-corpus/load_qdrant.py). Only chunks at least
# SERMON_MIN_COS close are kept - a high bar, so unrelated questions get no recommendation at all.
SERMON_COLLECTION = "sermons_bge_m3_1024"
SERMON_MIN_COS = float(os.environ.get("SERMON_MIN_COS", "0.65"))   # 0 or above 1 turns it off
SERMON_MAX = int(os.environ.get("SERMON_MAX", "3"))               # sermons shown


def sermon_recommendations(q_vec, min_cos: float | None = None, limit: int | None = None) -> list[dict]:
    """Sermons with a chunk close to the query: best chunk per sermon, closest first. Empty when
    nothing clears the bar or the collection is missing (the Bible search never fails because of it)."""
    min_cos = SERMON_MIN_COS if min_cos is None else min_cos
    limit = SERMON_MAX if limit is None else limit
    if not (q_vec and QDRANT_URL and QDRANT_API_KEY) or not 0 < min_cos <= 1:
        return []
    t = time.time()
    try:
        r = qdrant_session().post(
            f"{QDRANT_URL}/collections/{SERMON_COLLECTION}/points/search", headers=QDRANT_HEADERS, timeout=10,
            json={"vector": q_vec, "limit": 30, "with_payload": True, "score_threshold": min_cos - 0.05,
                  # the int8 index finds the candidates, the full vectors give the true cosine the bar needs
                  "params": {"hnsw_ef": 256, "quantization": {"rescore": True, "oversampling": 3.0}}})
        res = r.json().get("result", []) if r.status_code == 200 else []
        # Qdrant applies score_threshold to the int8 estimate, before re-scoring: chunks with a true
        # cosine of 0.62 came back under a 0.65 bar (seen 2026-11-17). The bar is applied here again.
        res = [h for h in res if h["score"] >= min_cos]
    except Exception as err:
        print(f"Qdrant sermon search error: {err}")
        return []
    LAST_TIMINGS["sermon_ms"] = round((time.time() - t) * 1000, 1)
    out, seen = [], {}
    for h in res:                                      # best first
        p = h["payload"]
        if p["sermon_id"] in seen:
            seen[p["sermon_id"]]["matching_chunks"] += 1
            continue
        if len(out) >= limit:
            continue
        rec = {"sermon_id": p["sermon_id"], "author": p.get("author"), "title": p.get("title"),
               "date": p.get("date"), "url": p.get("url"), "lang": p.get("lang"), "series": p.get("series"),
               "bible_references": p.get("bible_references") or [],
               "machine_translated": bool(p.get("machine_translated")),
               "snippet": p.get("text"), "chunk": p.get("chunk"), "chunks_in_sermon": p.get("chunks_in_sermon"),
               "score": round(h["score"], 3), "matching_chunks": 1}
        seen[p["sermon_id"]] = rec
        out.append(rec)
    return out


TITLE_WEIGHT = float(os.environ.get("TITLE_WEIGHT", "0.25"))   # 0 turns the title channel off
TITLE_MIN = float(os.environ.get("TITLE_MIN", "0.70"))         # a title must be this close to the query to count
TITLE_SHOW = float(os.environ.get("TITLE_SHOW", "0.85"))       # ... and this close to be shown as a named passage
TITLE_STRONG = float(os.environ.get("TITLE_STRONG", "4.0"))    # weight of such a clear named-passage match: above
                                                               # anything the text levels can add up to, so it comes first
NAMED_MARK_MAX = 30                                            # a named passage this short has its verses marked as hits
TITLE_TOP = 5
_TITLES = {"items": None, "vecs": None, "tried": False}


def title_index():
    """Vectors of passage titles (curated named passages + section headings), made by
    pipeline/graph/embed_items.py. Read once; without the files the title channel is simply off."""
    if not _TITLES["tried"]:
        _TITLES["tried"] = True
        try:
            import numpy as np
            _TITLES["items"] = json.loads((ROOT / "graph/out/title_items.json").read_text())
            _TITLES["vecs"] = np.load(ROOT / "graph/out/title_vectors.npy")
            print(f"titles: {len(_TITLES['items'])} title vectors loaded", flush=True)
        except Exception as err:
            print(f"titles: not available, title channel off ({err})", flush=True)
    return _TITLES["items"], _TITLES["vecs"]


_TITLE_STOP = set("a az és egy the of and in on to for is van hol mit ki".split())


def _title_words(text: str) -> list[str]:
    return [w for w in re.findall(r"\w+", fold(text)) if len(w) >= 3 and w not in _TITLE_STOP]


def _covers(q_words: list[str], name: str) -> bool:
    """True when every word of the name appears in the query (same first 5 letters, so endings may differ)."""
    n_words = _title_words(name)
    if not n_words or len(q_words) > len(n_words) + 2:      # only when the name is most of the query: in a long
        return False                                        # question a short name's words turn up by chance
    return all(any(q[:min(5, len(q), len(w))] == w[:min(5, len(q), len(w))] for q in q_words)
                                 for w in n_words)


def qdrant_titles(q_vec) -> list | None:
    """The 60 closest title points (level = "title", loaded by pipeline/graph/load_titles_qdrant.py), as
    (cosine, item) pairs. None when Qdrant is not set up, fails, or holds no titles."""
    if not (QDRANT_URL and QDRANT_API_KEY) or os.environ.get("TITLE_SOURCE") == "files":
        return None
    try:
        r = qdrant_session().post(
            f"{QDRANT_URL}/collections/bible_bge_m3_1024/points/search", headers=QDRANT_HEADERS, timeout=10,
            json={"vector": q_vec, "limit": 60, "with_payload": True,
                  "params": {"exact": True},          # 12,000 titles: an exact scan is cheap, and the
                  # thresholds (0.70 / 0.85) need true cosines, not the quantized index's estimates
                  "filter": {"must": [{"key": "level", "match": {"value": "title"}}]}})
        res = r.json().get("result", []) if r.status_code == 200 else []
    except Exception as err:
        print(f"Qdrant title search error: {err}")
        return None
    if not res:
        return None
    LAST_TIMINGS["title_source"] = "qdrant"
    return [(h["score"], {"kind": h["payload"]["kind"], "id": h["payload"]["title_id"], "label": h["payload"]["label"],
                          "text": h["payload"]["text"], "lang": h["payload"]["lang"], "ranges": h["payload"]["ranges"]})
            for h in res]


def title_hits(q_vec, query_str: str = "") -> list[dict]:
    """The titles closest to the query, best first: one entry per named passage / per heading range,
    only those at least TITLE_MIN close. Each: {kind, id, label, cos, ranges}."""
    if TITLE_WEIGHT <= 0:
        return []
    cands = qdrant_titles(q_vec)                       # [(cosine, item)], best first
    if cands is None:                                  # Qdrant has no titles / failed: the local files
        items, vecs = title_index()
        if items is None:
            return []
        import numpy as np
        q = np.asarray(q_vec, dtype=np.float32)
        sims = vecs @ (q / np.linalg.norm(q))
        cands = [(float(sims[k]), items[k]) for k in np.argsort(-sims)[:60]]
        LAST_TIMINGS["title_source"] = "files"
    q_words = _title_words(query_str)
    out, seen = [], {}
    for cos, it in cands:
        if cos < TITLE_MIN:
            break
        key = it["id"] if it["kind"] == "curated" else tuple(it["ranges"][0])
        # a clear match: very close, or close and every word of the name is in the query
        strong = it["kind"] == "curated" and (cos >= TITLE_SHOW or _covers(q_words, it["text"]))
        if key in seen:
            if strong:
                seen[key]["strong"] = True
            continue
        if len(out) >= TITLE_TOP:
            continue
        seen[key] = {"kind": it["kind"], "id": it["id"], "label": it["label"], "matched": it["text"],
                     "cos": cos, "ranges": it["ranges"], "strong": strong}
        out.append(seen[key])
    if any(t["kind"] == "curated" and t["cos"] >= TITLE_SHOW for t in out):
        for t in out:                                          # a near-exact name wins over word-cover matches
            t["strong"] = t["kind"] == "curated" and t["cos"] >= TITLE_SHOW   # ("nagy missziói parancs" vs "nagy parancsolat")
    out.sort(key=lambda t: (not t["strong"], -t["cos"]))       # clear matches first
    return out


def search_qdrant_rrf(query_str: str, lang: str = "hu", fusion: dict = None):
    """Executes live 3-level vector search on Qdrant Cloud and calculates true RRF fusion."""
    if not QDRANT_URL or not QDRANT_API_KEY:
        return None, None

    from collections import defaultdict
    from concurrent.futures import ThreadPoolExecutor

    t_embed = time.time()
    q_vec = get_embedding(query_str)
    LAST_TIMINGS["embed_ms"] = round((time.time() - t_embed) * 1000, 1)
    LAST_TIMINGS["q_vec"] = q_vec                     # reused by sermon_recommendations (no second embedding)
    w_v = fusion.get("verse_weight", 0.50) if fusion else 0.50
    w_w = fusion.get("window_weight", 0.25) if fusion else 0.25
    w_p = fusion.get("pericope_weight", 0.25) if fusion else 0.25

    levels = [("verse", w_v), ("window", w_w), ("pericope", w_p)]
    verse_rrf = defaultdict(float)
    verse_details = {}
    other = "en" if lang == "hu" else "hu"

    def search_level(job):
        src_lang, lvl = job
        body = {
            "vector": q_vec,
            "limit": QDRANT_LIMIT,
            "with_payload": True,
            **QDRANT_SEARCH_PARAMS,
            "filter": {
                "must": [
                    {"key": "lang", "match": {"value": src_lang}},
                    {"key": "level", "match": {"value": lvl}}
                ]
            }
        }
        try:
            r = qdrant_session().post(
                f"{QDRANT_URL}/collections/bible_bge_m3_1024/points/search",
                headers=QDRANT_HEADERS, json=body, timeout=10)
            return r.json().get("result", []) if r.status_code == 200 else []
        except Exception as err:
            print(f"Qdrant {src_lang}/{lvl} search error: {err}")
            return []

    # The same question is also asked of the other language's index (BGE-M3 is multilingual and verse
    # ids are shared), and that evidence counts CROSS_LANG_WEIGHT as much. On the 198 eval questions this
    # raised PrimaryHit@5 from 0.833 to 0.864 and MRR from 0.635 to 0.683 (Recall@10 unchanged).
    sources = [(lang, 1.0)] + ([(other, CROSS_LANG_WEIGHT)] if CROSS_LANG_WEIGHT > 0 else [])
    jobs = [(src, lvl) for src, _ in sources for lvl, _ in levels]
    t_q = time.time()
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        results = list(pool.map(search_level, jobs))
    LAST_TIMINGS["qdrant_ms"] = round((time.time() - t_q) * 1000, 1)

    k = 0
    for src, scale in sources:
        for lvl, weight in levels:
            hits = results[k]
            k += 1
            for rank, h in enumerate(hits):
                cos = h["score"]
                vids = h["payload"].get("verse_ids", [])
                heading = h["payload"].get("heading") if src == lang else None
                rrf_contrib = scale * weight / (60.0 + rank + 1)
                for v in vids:
                    verse_rrf[v] += rrf_contrib
                    d = verse_details.setdefault(v, {"cos": cos, "heading": heading, "ranks": {}, "scores": {}})
                    d["ranks"][lvl] = min(d["ranks"].get(lvl, rank + 1), rank + 1)
                    d["scores"][lvl] = d["scores"].get(lvl, 0.0) + rrf_contrib
                    if heading and not d["heading"]:
                        d["heading"] = heading
                    if cos > d["cos"]:
                        d["cos"] = cos

    # Fourth channel: titles. A passage whose NAME matches the query ("Jézus hegyi beszéde") gets
    # every verse of its range raised, as if the whole range had been found at that rank.
    titles = title_hits(q_vec, query_str)
    LAST_TIMINGS["title_hits"] = titles
    for rank, t in enumerate(titles):
        contrib = (TITLE_STRONG if t["strong"] else TITLE_WEIGHT) / (60.0 + rank + 1)
        verses = list(dict.fromkeys(v for s_osis, e_osis in t["ranges"]
                                    for v in section_osis_list(s_osis, e_osis, "rk2011")))
        mark = t["strong"] and len(verses) <= NAMED_MARK_MAX
        for v in verses:
            if True:
                verse_rrf[v] += contrib
                d = verse_details.setdefault(v, {"cos": t["cos"], "heading": None, "ranks": {}, "scores": {}})
                d["ranks"]["title"] = min(d["ranks"].get("title", rank + 1), rank + 1)
                d["scores"]["title"] = d["scores"].get("title", 0.0) + contrib
                if mark:
                    d["named"] = True

    if not verse_rrf:
        return None, None

    sorted_verses = sorted(verse_rrf.items(), key=lambda x: x[1], reverse=True)
    return sorted_verses, verse_details


# Load books mapping
BOOKS_BY_OSIS = {}
BOOKS_BY_ORD = {}
for row in con.execute("SELECT ord, osis, testament, name_hu, name_en FROM books").fetchall():
    BOOKS_BY_OSIS[row[1]] = {"ord": row[0], "osis": row[1], "testament": row[2], "name_hu": row[3], "name_en": row[4]}
    BOOKS_BY_ORD[row[0]] = BOOKS_BY_OSIS[row[1]]

# Precompute integer verse ranges for pericope headings per translation_id ("rk2011", "bsb")
def _osis_to_base_vid(osis: str) -> int:
    parts = osis.split(".")
    if len(parts) != 3:
        return 0
    b_ord = BOOKS_BY_OSIS.get(parts[0], {}).get("ord", 0)
    try:
        return b_ord * 1_000_000 + int(parts[1]) * 1_000 + int(parts[2])
    except ValueError:
        return 0


HEADINGS_INDEX: dict[str, list[tuple[int, int, str, str, str]]] = {}
for tid, s_osis, e_osis, title in con.execute("SELECT translation_id, osis_start, osis_end, title FROM headings").fetchall():
    s_vid = _osis_to_base_vid(s_osis)
    e_vid = _osis_to_base_vid(e_osis or s_osis)
    HEADINGS_INDEX.setdefault(tid, []).append((s_vid, e_vid, s_osis, e_osis or s_osis, title))
for tid in HEADINGS_INDEX:
    HEADINGS_INDEX[tid].sort(key=lambda x: (x[0], x[1]))


def get_pericope_for_osis(osis: str, trans: str = "rk2011"):
    """Resolve the matching pericope heading using numeric verse IDs and translation language."""
    vid = _osis_to_base_vid(osis)
    if not vid:
        return osis, osis, None
    t = trans.lower()
    if t in ("bsb", "kjv"):
        heading_tid = "bsb"
    elif t in ("ruf", "efo") and t in HEADINGS_INDEX:
        heading_tid = t
    else:
        heading_tid = "rk2011"
    for s_vid, e_vid, s_osis, e_osis, title in HEADINGS_INDEX.get(heading_tid, ()):
        if s_vid <= vid <= e_vid:
            return s_osis, e_osis, title
    return osis, osis, None


# Translation codes to ord
TRANS_ORDS = {
    "karoli1908": 1,
    "rk2011": 2,
    "kjv": 3,
    "bsb": 4,
    "sblgnt": 5,
    "wlc": 6,
    "uf": 7,
    "ruf": 8,
    "knb": 9,
    "efo": 10,
}


def osis_to_verse_id(trans_code: str, osis: str) -> int | None:
    parts = osis.split(".")
    if len(parts) != 3:
        return None
    book_osis, ch_str, v_str = parts
    if book_osis not in BOOKS_BY_OSIS:
        return None
    try:
        ch, v = int(ch_str), int(v_str)
    except ValueError:
        return None
    t_ord = TRANS_ORDS.get(trans_code.lower(), 2)
    b_ord = BOOKS_BY_OSIS[book_osis]["ord"]
    return t_ord * 100_000_000 + b_ord * 1_000_000 + ch * 1_000 + v


def get_verse_row(osis: str, trans_code: str = "rk2011") -> dict:
    """Verse text in the requested translation. `pericope_title` is the real section heading of the
    Hungarian (rk2011) or English (bsb) text, or None where the text has no heading. A verse that the
    translation does not have comes back with empty text - never with text from another translation
    under the requested label, and never with a placeholder."""
    vid = osis_to_verse_id(trans_code, osis)
    parts = osis.split(".")
    book_osis = parts[0] if parts else ""
    b_info = BOOKS_BY_OSIS.get(book_osis, {})
    is_en = trans_code.lower() in ("bsb", "kjv")
    ref = f"{b_info.get('name_en' if is_en else 'name_hu', book_osis)} {parts[1]}:{parts[2]}" if len(parts) == 3 else osis
    _, _, title = get_pericope_for_osis(osis, trans_code)
    row = con.execute("SELECT text, text_plain FROM verses WHERE id = ?", (vid,)).fetchone() if vid else None
    return {
        "osis": osis,
        "ref": ref,
        "translation": trans_code,
        "text": row[0] if row else "",
        "text_plain": (row[1] or row[0]) if row else "",
        "pericope_title": title,
    }


TRANSLATION_LABELS = [
    ("rk2011", "RK2011"),
    ("ruf", "RUF"),
    ("uf", "UF"),
    ("efo", "EFO"),
    ("karoli1908", "Károli 1908"),
    ("knb", "KNB"),
    ("kjv", "KJV"),
    ("bsb", "BSB"),
]
_RENDERINGS: dict[str, dict[str, list]] = {}
# BSB tags whole phrases ("is my shepherd"), so its small words are not renderings of the word itself
EN_FUNCTION_WORDS = set("a an the and of to in that is was for it with as be by on not he she they his her him them i "
                        "you we me my our your this which or are were but from at so shall will have had has there "
                        "their when who whom then if do did does am been being into out up no nor these those its us".split())


def format_definition(text: str | None) -> str:
    """Dictionary entry as plain lines. The entries are outline-numbered ("1) ... 1a) ..." in BDB,
    "__I. ... __1. ..." in Abbott-Smith); each numbered point goes on its own line. Any leftover
    markup is removed."""
    t = re.sub(r"<br\s*/?>", "\n", text or "", flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = re.sub(r"\s*__(?=[IVX0-9a-z]+\.)", "\n", t)                    # Abbott-Smith points
    t = re.sub(r"\s+(?=\d+[a-z]?\d*[a-z]?\) )", "\n", t)               # BDB points: 1) 1a) 1a1)
    return "\n".join(line.strip() for line in t.split("\n") if line.strip())


def word_in_verse(strong: str, osis: str, pos: int | None) -> dict | None:
    """The original word at one place in the text: its exact form, its grammar spelled out, its
    literal gloss, and how each translation renders that very word in that verse."""
    vid = _osis_to_base_vid(osis)
    row = con.execute("SELECT lang, tokens FROM verse_tokens WHERE id = ?", (vid,)).fetchone() if vid else None
    if not row:
        return None
    tokens = json.loads(row[1])                         # [pos, surface, surface_plain, lemma, strong, morph, translit, gloss]
    tok = next((t for t in tokens if t[0] == pos and t[4] == strong), None) or \
        next((t for t in tokens if t[4] == strong), None)
    if not tok:
        return None
    import morph
    translations = []
    for tid, label in TRANSLATION_LABELS:
        if V2_TRANSLATIONS and tid not in V2_TRANSLATIONS:
            continue
        al = con.execute("SELECT words FROM verse_alignments WHERE id = ?",
                         (TRANS_ORDS[tid] * 100_000_000 + vid,)).fetchone()
        words = [re.sub(r"^[^\w]+|[^\w]+$", "", w[0]) for w in (json.loads(al[0]) if al else [])
                 if len(w) > 2 and w[2] == tok[0] and w[1] == strong and link_ok(w)]
        if words:
            translations.append({"id": tid, "label": label, "text": " ".join(words)})
    return {
        "osis": osis,
        "ref": get_verse_row(osis, "rk2011")["ref"],
        "surface": tok[1].strip(".,;:·׃ \u2019\u201d\u201c"),
        "translit": tok[6],
        "parsing": morph.describe(tok[5], row[0]),
        "gloss": tok[7],
        "translations": translations,
    }


# A machine-made word link below this confidence is not shown: the word stays in the text but is not
# clickable, and it is not listed as "how this verse renders the word". Measured on RK2011 (2026-11-17):
# below 0.7 about 45 % of the links read wrong, 0.7-0.8 about 15 %, 0.8-0.9 about 10 %, above that almost
# none; the BSB's own tags (source "bsb") are not machine links and always stay.
ALIGN_MIN_CONF = float(os.environ.get("ALIGN_MIN_CONF", "0.8"))


def link_ok(w) -> bool:
    """Should this alignment entry ([surface, strong, pos, source, confidence]) be shown as a link?"""
    if len(w) < 5 or not w[1]:
        return True
    return w[3] == "bsb" or (w[4] or 0) >= ALIGN_MIN_CONF


def renderings_of(strong: str) -> dict[str, list]:
    """How the translations render a Strong's number across the whole Bible: {translation: [[word, count]]}.
    Built once per translation on first use from verse_alignments (machine links count only when both
    methods agreed). Hungarian forms are grouped by their first five letters and shown by the commonest form."""
    import unicodedata
    from collections import Counter, defaultdict
    for tid in ("rk2011", "bsb"):
        if tid in _RENDERINGS:
            continue
        groups: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
        lo = TRANS_ORDS[tid] * 100_000_000
        for (js,) in con.execute("SELECT words FROM verse_alignments WHERE id BETWEEN ? AND ?", (lo, lo + 99_999_999)):
            for w in json.loads(js):
                if len(w) > 4 and w[1] and (w[4] or 0) >= 0.8:
                    word = re.sub(r"^[^\w]+|[^\w]+$", "", w[0]).lower()
                    if word:
                        key = "".join(c for c in unicodedata.normalize("NFD", word) if not unicodedata.combining(c))
                        groups[w[1]][key[:5] if tid == "rk2011" else key][word] += 1
        table = {}
        for st, g in groups.items():
            ranked = sorted(g.values(), key=lambda c: -sum(c.values()))
            rows = [[c.most_common(1)[0][0], sum(c.values())] for c in ranked]
            if tid == "bsb":
                # BSB tags whole phrases ("is my shepherd"), so small words ride along with content
                # words. Drop them - unless they are most of what there is, i.e. the original word is
                # itself a function word (σύ -> you, your).
                content = [r for r in rows if r[0] not in EN_FUNCTION_WORDS]
                if sum(r[1] for r in content) >= 0.4 * sum(r[1] for r in rows):
                    rows = content
            floor = max(2, rows[0][1] * 0.03) if rows and rows[0][1] > 1 else 1     # drop one-off stray links
            table[st] = [r for r in rows if r[1] >= floor][:6]
        _RENDERINGS[tid] = table
    return {tid: _RENDERINGS[tid].get(strong, []) for tid in ("rk2011", "bsb")}


# ───────────────────────── graph (Neo4j) ─────────────────────────
# The knowledge graph built by pipeline/graph/build_graph_tables.py and pipeline/graph/load_neo4j.py: cross-references,
# people, places, events and their links. Read through Neo4j's HTTP Query API, the same call the
# Cloudflare Worker will make. If Neo4j is not running, names are simply not marked and the graph
# routes answer 503; search and reading keep working.

class GraphUnavailable(Exception):
    pass


def _graph_env() -> dict:
    env = {}
    path = ROOT / "graph" / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            key, sep, value = line.partition("=")
            if sep:
                env[key.strip()] = value.strip()
    env.update({k: v for k, v in os.environ.items() if k.startswith("NEO4J_")})
    return env


_GRAPH_ENV = _graph_env()


def graph_query(statement: str, **params) -> list[dict]:
    import base64
    import urllib.error
    import urllib.request
    if not _GRAPH_ENV.get("NEO4J_PASSWORD"):
        raise GraphUnavailable("A gráf nincs beállítva (pipeline/graph/.env). / The graph is not configured.")
    url = f"{_GRAPH_ENV.get('NEO4J_URL', 'http://localhost:7474').rstrip('/')}/db/{_GRAPH_ENV.get('NEO4J_DB', 'neo4j')}/query/v2"
    token = base64.b64encode(f"{_GRAPH_ENV.get('NEO4J_USER', 'neo4j')}:{_GRAPH_ENV['NEO4J_PASSWORD']}".encode()).decode()
    req = urllib.request.Request(url, method="POST", data=json.dumps({"statement": statement, "parameters": params}).encode(),
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          "Authorization": f"Basic {token}"})
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as err:
        raise GraphUnavailable(f"Neo4j error {err.code}: {err.read().decode(errors='replace')[:300]}")
    except (urllib.error.URLError, TimeoutError, OSError) as err:
        raise GraphUnavailable(f"A gráf nem érhető el ({getattr(err, 'reason', err)}). / The graph is unreachable.")
    if data.get("errors"):
        raise GraphUnavailable(f"Neo4j error: {data['errors']}")
    fields = data["data"]["fields"]
    return [dict(zip(fields, row)) for row in data["data"]["values"]]


_NAMES = {"map": None, "tried": 0.0}


def name_entities() -> dict:
    """(osis, strong) -> entity id for every person/place/... named in a verse. Read once from the
    graph (about 33,000 links); retried at most once a minute while Neo4j is down."""
    if _NAMES["map"] is None and time.time() - _NAMES["tried"] > 60:
        _NAMES["tried"] = time.time()
        try:
            rows = graph_query("""MATCH (v:Verse)-[m:MENTIONS {via: 'name'}]->(e:Entity)
                                  WHERE m.strong IS NOT NULL RETURN v.osis AS v, m.strong AS s, e.id AS e""")
            table = {}
            for r in rows:
                for s in r["s"].split(","):
                    table.setdefault((r["v"], s), r["e"])
            _NAMES["map"] = table
            print(f"graph: {len(table):,} names in verses", flush=True)
            entity_info()                                   # is_name_word compares with the entity's name
        except GraphUnavailable as err:
            print(f"graph: names not marked - {err}", flush=True)
    return _NAMES["map"] or {}


_NAME_STOP_EN = set(
    "a an the and of to in that is was for it with as be by on not he she they his her him them i you we me my our "
    "your this which or are were but from at so shall will have had has there their when who whom then if do did does "
    "am been being into out up no nor these those its us now o oh behold thus after all also even yet therefore while "
    "what how why where here said went came let may".split())


def is_name_word(surface: str, conf, trans: str, ent: str) -> bool:
    """Is this translated word really the name? The alignment links whole phrases in the BSB
    ("of Gibeon": both words carry the name's number) and makes some wrong links in Hungarian.
    Measured 2026-11-15: without this rule 41 % of English and about 10 % of Hungarian name links
    were not names; with it about 1 %.
    English: a capitalised word that is not a function word. Other languages: the word starts like
    the entity's name, or it is capitalised and the link is confident (>= 0.8)."""
    word = re.sub(r"^\W+", "", surface)
    if not word:
        return False
    if trans in ("bsb", "kjv"):
        return word[0].isupper() and fold(word).replace(" ", "") not in _NAME_STOP_EN
    name = (_ENTITY_INFO.get(ent) or {}).get("name_hu")
    if name and fold(word).replace(" ", "").startswith(fold(name).replace(" ", "")[:4]):
        return True
    return word[0].isupper() and (conf or 0) >= 0.8


def mark_names(osis: str, words: list[dict], trans: str = "rk2011") -> list[dict]:
    """Adds `entity` to every word that names a person or place in this verse (see is_name_word).
    Words may carry `_conf` (the alignment confidence); it is removed here."""
    table = name_entities()
    for w in words:
        conf = w.pop("_conf", w.get("confidence"))
        ent = table.get((osis, w.get("strong"))) if table and w.get("strong") else None
        if ent and is_name_word(w.get("surface") or "", conf, trans, ent):
            w["entity"] = ent
    return words


def verse_sort_key(osis: str):
    b, c, v = osis.split(".")
    return (BOOKS_BY_OSIS.get(b, {}).get("ord", 99), int(c), int(v))


def related_passages(sources: list[str], exclude: list[str], trans: str, limit: int = 5) -> list[dict]:
    """Cross-references of the given verses (OpenBible, ranked by votes; a target reached from
    several verses adds up its votes), without the verses already on screen."""
    rows = graph_query("""
        UNWIND $sources AS o
        MATCH (:Verse {osis: o})-[x:XREF]->(t:Verse)
        WHERE NOT t.osis IN $exclude
        WITH t, sum(x.votes) AS votes, max(x.to_end) AS to_end, count(*) AS links
        ORDER BY votes DESC LIMIT $limit
        RETURN t.osis AS osis, votes, to_end, links""",
        sources=sources, exclude=sources + exclude, limit=limit)
    out = []
    for r in rows:
        span = [r["osis"]]
        if r["to_end"]:
            span = section_osis_list(r["osis"], r["to_end"], trans)[:8] or span
        verses = [v for v in (passage_verse(o, trans) for o in span) if v]
        if not verses:
            continue
        out.append({
            "osis": r["osis"], "to_end": r["to_end"], "ref": range_label(verses),
            "votes": r["votes"], "links": r["links"],
            "section": get_pericope_for_osis(r["osis"], trans)[2],     # the heading of this translation
            "verses": verses,
        })
    return out


_ENTITY_Q = """
MATCH (e:Entity {id: $id})
WITH e, {id: 0} AS _
RETURN e {.*} AS e,
  [(e)-[r:CHILD_OF]->(p) | p {.id, .name_hu, .name_en, .inferred, uncertain: r.uncertain}] AS parents,
  [(c)-[r:CHILD_OF]->(e) | c {.id, .name_hu, .name_en, .inferred, uncertain: r.uncertain}] AS children,
  [(e)-[r:SIBLING_OF]-(s) | s {.id, .name_hu, .name_en, uncertain: r.uncertain}] AS siblings,
  [(e)-[r:PARTNER_OF]-(s) | s {.id, .name_hu, .name_en, uncertain: r.uncertain}] AS partners,
  [(e)-[:DESCENDANT_OF]->(a) | a {.id, .name_hu, .name_en}] AS ancestors,
  [(e)-[:MEMBER_OF]->(g) | g {.id, .name_hu, .name_en}] AS groups,
  [(e)-[:FOUNDED_BY]->(f) | f {.id, .name_hu, .name_en}] AS founders,
  [(x)-[:FOUNDED_BY]->(e) | x {.id, .name_hu, .name_en}] AS founded,
  [(e)-[:TOOK_PART_IN]->(ev) | ev {.id, .name_en, .start_year,
      places: [(ev)-[:HAPPENED_AT]->(pl) | pl {.id, .name_hu, .name_en}]}] AS events,
  [(ev)-[:HAPPENED_AT]->(e) | ev {.id, .name_en, .start_year}] AS events_here,
  [(p)-[:TOOK_PART_IN]->(e) | p {.id, .name_hu, .name_en}] AS participants,
  [(e)-[:HAPPENED_AT]->(pl) | pl {.id, .name_hu, .name_en}] AS places,
  [(e)-[:PART_OF]->(x) | x {.id, .name_en, .start_year}] AS part_of,
  [(x)-[:PART_OF]->(e) | x {.id, .name_en, .start_year}] AS parts,
  [(m)-[:MEMBER_OF]->(e) | m {.id, .name_hu, .name_en}][..60] AS members,
  COUNT { (m)-[:MEMBER_OF]->(e) } AS member_count,
  [(e)-[:NAMED_BY]->(l) | l {.strong, .lemma}] AS words,
  [(v)-[m:MENTIONS]->(e) WHERE m.via <> 'group' | v.osis] AS verses
"""


_DESC_DB = {"con": None, "tried": False}
_TR_DB: dict = {"con": None, "at": 0.0}
_TR_HIT: dict[str, str] = {}


def hu_text(en: str | None) -> str | None:
    """Hungarian machine translation of an English text, from pipeline/graph/out/translations.sqlite
    (pipeline/translate-api/translate_all.py; keyed by the SHA-1 of the English). None when not translated yet."""
    if not en or not en.strip():
        return None
    import hashlib
    h = hashlib.sha1(en.strip().encode()).hexdigest()
    if h in _TR_HIT:
        return _TR_HIT[h]
    if _TR_DB["con"] is None and time.time() - _TR_DB["at"] > 60:
        _TR_DB["at"] = time.time()
        try:
            c = sqlite3.connect(f"file:{ROOT / 'graph/out/translations.sqlite'}?mode=ro", uri=True, check_same_thread=False)
            c.execute("SELECT 1 FROM translations LIMIT 1")
            _TR_DB["con"] = c
        except Exception as err:
            print(f"translations: not available ({err})", flush=True)
    if _TR_DB["con"] is None:
        return None
    row = _TR_DB["con"].execute("SELECT hu FROM translations WHERE hash = ?", (h,)).fetchone()
    if row:
        _TR_HIT[h] = row[0]
    return row[0] if row else None


def add_hungarian(obj):
    """Walk an API response and put the Hungarian translation beside every English text that has one:
    brief -> brief_hu, summary -> summary_hu, a description's text / title -> text_hu / title_hu,
    an event's English title -> name_hu. Texts not translated yet are left as they are."""
    if isinstance(obj, list):
        for x in obj:
            add_hungarian(x)
    elif isinstance(obj, dict):
        for k in ("brief", "summary"):
            if isinstance(obj.get(k), str) and obj[k] and f"{k}_hu" not in obj:
                t = hu_text(obj[k])
                if t:
                    obj[f"{k}_hu"] = t
        if (obj.get("kind") == "event" or str(obj.get("id") or "").startswith("event:")) and obj.get("name_en") and not obj.get("name_hu"):
            t = hu_text(obj["name_en"])
            if t:
                obj["name_hu"] = t
        if obj.get("lang") == "en" and isinstance(obj.get("text"), str) and "source" in obj and "text_hu" not in obj:
            t = hu_text(obj["text"])
            if t:
                obj["text_hu"] = t
                obj["title_hu"] = hu_text(obj.get("title")) if obj["source"] in ("easton", "smith", "isbe") else None
        for v in list(obj.values()):
            if isinstance(v, (dict, list)):
                add_hungarian(v)


def descriptions_for(kind: str, target: str) -> list[dict]:
    """Dictionary descriptions of a graph item ('entity') or of a Strong's number ('word') from the
    `descriptions` table made by pipeline/graph/import_descriptions.py - each with its source and a note on
    where the text comes from. Empty when the table is not there."""
    if not _DESC_DB["tried"]:
        _DESC_DB["tried"] = True
        try:
            c = sqlite3.connect(f"file:{ROOT / 'graph/out/graph.sqlite'}?mode=ro", uri=True, check_same_thread=False)
            c.execute("SELECT 1 FROM descriptions LIMIT 1")
            _DESC_DB["con"] = c
        except Exception as err:
            print(f"descriptions: not available ({err})", flush=True)
    if not _DESC_DB["con"]:
        return []
    order = {"wikipedia_hu": 0, "passage": 1, "hitchcock": 2, "easton": 3, "smith": 4, "isbe": 5, "bdb": 6,
             "wikipedia_en": 7, "tipnr": 8}
    con = _DESC_DB["con"]
    if "has_url" not in _DESC_DB:
        _DESC_DB["has_url"] = "url" in [r[1] for r in con.execute("PRAGMA table_info(descriptions)")]
    url = "url" if _DESC_DB["has_url"] else "NULL"
    rows = con.execute(f"SELECT source, lang, title, text, note, {url} FROM descriptions "
                       "WHERE target_kind = ? AND target_id = ?", (kind, target)).fetchall()
    # Wikipedia summaries are imported but not shown (Aron, 2026-11-16: not a biblical source).
    # DESCRIPTION_HIDE="" shows them again.
    hide = set(os.environ.get("DESCRIPTION_HIDE", "wikipedia_hu,wikipedia_en").split(","))
    return [{"source": r[0], "lang": r[1], "title": r[2], "text": r[3], "note": r[4], "url": r[5]}
            for r in sorted(rows, key=lambda r: (order.get(r[0], 9), -len(r[3]))) if r[0] not in hide]


def entity_details(eid: str, trans: str, here: str | None = None, vfrom: int = 0, vn: int = 12) -> dict | None:
    """vfrom / vn: which of the item's verses to return (the card's 'more' button asks for the next ones)."""
    rows = graph_query(_ENTITY_Q, id=eid)
    if not rows:
        return None
    r = rows[0]
    e = r.pop("e")
    by_year = lambda x: (x.get("start_year") is None, x.get("start_year") or 0)
    for key in ("events", "events_here", "parts", "part_of"):
        r[key] = sorted(r[key], key=by_year)
    verses = sorted(set(r.pop("verses")), key=verse_sort_key)
    ordered = ([here] if here in verses else []) + [v for v in verses if v != here]
    shown = ordered[max(0, vfrom):max(0, vfrom) + max(1, min(vn, 200))]
    return {
        **{k: e.get(k) for k in ("id", "kind", "name_en", "name_hu", "gender", "brief", "summary", "article",
                                 "lat", "lon", "start_year", "strong", "inferred", "source")},
        **r,
        "verse_count": len(verses),
        "descriptions": descriptions_for("entity", eid),
        "verses": [{"osis": o, "ref": get_verse_row(o, trans)["ref"], "text": get_verse_row(o, trans)["text"],
                    "is_here": o == here} for o in shown],
        "source_note": "STEPBible TIPNR (CC BY 4.0)" if e.get("source") == "tipnr"
                       else "Theographic Bible Metadata (CC BY-SA 4.0)",
    }


_ENTITY_INFO: dict = {}
_NAME_FORMS: dict[str, dict] = {}       # translation -> {"names": {form: Counter(entity)}, "other": Counter(form)}
NAME_SKIP = {"LORD@Gen.1.1-Rev=H3068G"}  # the divine name is in almost every question; not a name to look up


def entity_info() -> dict:
    """id -> {kind, name_hu, name_en, brief, verse_count, first_osis}, read once from the graph."""
    if not _ENTITY_INFO:
        for r in graph_query("""MATCH (e:Entity) RETURN e.id AS id, e.kind AS kind, e.name_hu AS name_hu,
                                e.name_en AS name_en, e.brief AS brief, e.verse_count AS verse_count,
                                e.first_osis AS first_osis, e.start_year AS start_year"""):
            _ENTITY_INFO[r.pop("id")] = r
    return _ENTITY_INFO


def name_forms(trans: str) -> dict:
    """Every form a name takes in this translation's text ("Dávid", "Dávidnak", "Dávidot" ...), counted
    per entity from the word alignment, plus how often the same form is NOT a name ("áron" = at a price).
    Built once per translation (about 2 s)."""
    if trans in _NAME_FORMS:
        return _NAME_FORMS[trans]
    from collections import Counter, defaultdict
    table = name_entities()
    if not table:
        raise GraphUnavailable("A gráf nem érhető el. / The graph is unreachable.")
    names: dict[str, Counter] = defaultdict(Counter)
    other: Counter = Counter()
    lo = TRANS_ORDS.get(trans, 2) * 100_000_000
    for vid, js in con.execute("SELECT id, words FROM verse_alignments WHERE id BETWEEN ? AND ?", (lo, lo + 99_999_999)):
        rem = vid % 100_000_000
        osis = f"{BOOKS_BY_ORD.get(rem // 1_000_000, {}).get('osis')}.{rem % 1_000_000 // 1_000}.{rem % 1_000}"
        for w in json.loads(js):
            form = fold(w[0]).replace(" ", "")
            if not form:
                continue
            ent = table.get((osis, w[1])) if len(w) > 1 and w[1] else None
            if ent and is_name_word(w[0], w[4] if len(w) > 4 else None, trans, ent):
                names[form][ent] += 1
            else:
                other[form] += 1
    _NAME_FORMS[trans] = {"names": names, "other": other}
    return _NAME_FORMS[trans]


def find_names(q: str, trans: str, per_name: int = 8) -> list[dict]:
    """The names in a query, each with the people/places it can mean, commonest first.

    A word counts as a name when the Bible text uses that very form as a name (any ending the text
    has: "Bételben", "Pállal"), or, failing that, when it starts with an entity's Hungarian name of
    at least 4 letters. A form that is more often an ordinary word ("áron") counts only when typed
    with a capital letter."""
    forms, info = name_forms(trans), entity_info()
    out, seen = [], set()
    for raw in re.findall(r"[^\W\d_]{3,}", q):
        key = fold(raw).replace(" ", "")
        if key in seen:
            continue
        seen.add(key)
        counts = forms["names"].get(key)
        n_name = sum(counts.values()) if counts else 0
        n_other = forms["other"].get(key, 0)
        capital = raw[0].isupper()
        if counts and not (n_name > n_other or (capital and n_name * 3 >= n_other)):
            counts = None
        how = "form"
        if not counts and len(key) >= 4 and capital:
            prefix = [(len(fold(i["name_hu"] or "")), eid) for eid, i in info.items()
                      if i.get("name_hu") and len(fold(i["name_hu"])) >= 4 and key.startswith(fold(i["name_hu"]).replace(" ", ""))]
            if prefix:
                longest = max(p[0] for p in prefix)
                counts = {eid: info[eid].get("verse_count") or 0 for n, eid in prefix if n == longest}
                how = "prefix"
        if not counts:
            continue
        cands = [(eid, n) for eid, n in sorted(counts.items(), key=lambda x: -x[1]) if eid not in NAME_SKIP and eid in info]
        if how == "form" and cands:
            # a person met once under a form that is overwhelmingly someone else's is an alignment slip
            cands = [(eid, n) for eid, n in cands if n >= max(2, 0.01 * cands[0][1]) or n == cands[0][1]]
        if not cands:
            continue
        total = sum(n for _, n in cands)
        out.append({
            "word": raw, "match": how,
            "candidates": [{
                "id": eid, "kind": info[eid]["kind"], "name_hu": info[eid]["name_hu"], "name_en": info[eid]["name_en"],
                "brief": info[eid]["brief"], "verse_count": info[eid]["verse_count"],
                "first_ref": get_verse_row(info[eid]["first_osis"], trans)["ref"] if info[eid].get("first_osis") else None,
                "share": round(n / total, 3) if total else None,
            } for eid, n in cands[:per_name]],
            "more": max(0, len(cands) - per_name),
        })
    return out


# ── questions the graph answers exactly: "Dávid fiai", "Pál és Barnabás", "Ruth és Dávid kapcsolata" ──
# A query word (accent-free) -> what is asked. Forms are listed one by one: a stem would also catch
# ordinary words ("fia" -> "fiatal").
_REL_WORDS = {
    "sons": "fia fiai fiat fiait fiainak fiaira son sons",
    "daughters": "lanya lanyai lanyat lanyait leanya leanyai leanyat leanyait daughter daughters",
    "children": "gyermeke gyermekei gyermeket gyermekeit gyereke gyerekei child children offspring",
    "father": "apja apjat atyja atyjat edesapja father",
    "mother": "anyja anyjat edesanyja mother",
    "parents": "szulei szuleit parents",
    "spouse": "felesege feleseget felesegei feleseges ferje ferjet hazastarsa hazastarsai wife wives husband spouse",
    "siblings": "testvere testverei testveret testvereit batyja occse novere huga fivere fiverei noverei "
                "brother brothers sister sisters siblings",
    "ancestors": "osei oseit felmenoi csaladfaja nemzetsegtablaja ancestors ancestry genealogy",
    "descendants": "leszarmazottai leszarmazottait utodai utodait descendants",
    "relation": "kapcsolata kapcsolatuk kapcsolat rokonsaga rokonsag rokona rokonok related relationship relation",
    "events": "tortent tortentek tortenik esemenyek esemenyei esemeny happened events event",
}
REL_WORD = {w: rel for rel, words in _REL_WORDS.items() for w in words.split()}
REL_TITLE = {  # (hu, en)
    "sons": ("fiai", "sons"), "daughters": ("lányai", "daughters"), "children": ("gyermekei", "children"),
    "father": ("apja", "father"), "mother": ("anyja", "mother"), "parents": ("szülei", "parents"),
    "spouse": ("házastársa", "spouse"), "siblings": ("testvérei", "siblings"), "ancestors": ("ősei", "ancestors"),
    "descendants": ("leszármazottai", "descendants"), "events": ("eseményei", "events"),
}
_REL_Q = {
    "sons": "MATCH (x)-[r:CHILD_OF]->(e) WHERE x.gender = 'Male'",
    "daughters": "MATCH (x)-[r:CHILD_OF]->(e) WHERE x.gender = 'Female'",
    "children": "MATCH (x)-[r:CHILD_OF]->(e)",
    "father": "MATCH (e)-[r:CHILD_OF]->(x) WHERE x.gender = 'Male'",
    "mother": "MATCH (e)-[r:CHILD_OF]->(x) WHERE x.gender = 'Female'",
    "parents": "MATCH (e)-[r:CHILD_OF]->(x)",
    "spouse": "MATCH (e)-[r:PARTNER_OF]-(x)",
    "siblings": "MATCH (e)-[r:SIBLING_OF]-(x)",
}
_REF_FIELDS = "{.id, .kind, .name_hu, .name_en, .gender, .inferred, .brief, .verse_count, .start_year}"
_EVENT_FIELDS = _REF_FIELDS[:-1] + ", places: [(x)-[:HAPPENED_AT]->(pl) | pl {.id, .name_hu, .name_en}]}"


def _relatives(eid: str, rel: str) -> list[dict]:
    if rel in _REL_Q:
        return graph_query(f"""MATCH (e:Entity {{id: $id}}) {_REL_Q[rel]}
                               RETURN DISTINCT x {_REF_FIELDS} AS x, r.uncertain AS uncertain
                               ORDER BY x.verse_count DESC""", id=eid)
    if rel == "ancestors":
        return graph_query(f"""MATCH p = (e:Entity {{id: $id}})-[:CHILD_OF*1..60]->(x)
                               WITH x, min(length(p)) AS generation
                               RETURN x {_REF_FIELDS} AS x, generation ORDER BY generation""", id=eid)
    if rel == "descendants":
        return graph_query(f"""MATCH p = (x)-[:CHILD_OF*1..60]->(e:Entity {{id: $id}})
                               WITH x, min(length(p)) AS generation
                               RETURN x {_REF_FIELDS} AS x, generation ORDER BY generation, x.verse_count DESC""",
                           id=eid)        # everyone: the page shows the first generations and opens the rest on request
    if rel == "events":
        return graph_query(f"""MATCH (e:Entity {{id: $id}})
                               CALL (e) {{
                                 MATCH (e)-[:TOOK_PART_IN]->(x) RETURN x
                                 UNION MATCH (x)-[:HAPPENED_AT]->(e) RETURN x
                                 UNION MATCH (e)<-[:HAPPENED_AT]-(:Event)<-[:PART_OF]-(x) RETURN x }}
                               RETURN DISTINCT x {_EVENT_FIELDS} AS x
                               ORDER BY x.start_year""", id=eid)
    return []


def family_path(a: str, b: str) -> list[dict] | None:
    """The shortest chain of parent / child / spouse / sibling links between two people: each step
    says what the next person is to the previous one."""
    rows = graph_query(f"""MATCH (a:Entity {{id: $a}}), (b:Entity {{id: $b}})
                           MATCH p = shortestPath((a)-[:CHILD_OF|PARTNER_OF|SIBLING_OF*..60]-(b))
                           RETURN [n IN nodes(p) | n {_REF_FIELDS}] AS nodes,
                                  [r IN relationships(p) | {{type: type(r), from: startNode(r).id}}] AS rels""", a=a, b=b)
    if not rows:
        return None
    nodes, rels = rows[0]["nodes"], rows[0]["rels"]
    steps = [{"entity": nodes[0], "as": None}]
    for prev, nxt, r in zip(nodes, nodes[1:], rels):
        female = nxt.get("gender") == "Female"
        if r["type"] == "CHILD_OF":
            role = ("mother" if female else "father") if r["from"] == prev["id"] else ("daughter" if female else "son")
        elif r["type"] == "PARTNER_OF":
            role = "wife" if female else "husband"
        else:
            role = "sister" if female else "brother"
        steps.append({"entity": nxt, "as": role})
    return steps


def verses_together(ids_a: list[str], ids_b: list[str]) -> dict | None:
    """The pair (one meaning of each name) named together in the most verses, and those verses."""
    rows = graph_query("""MATCH (a:Entity)<-[:MENTIONS {via: 'name'}]-(v:Verse)-[:MENTIONS {via: 'name'}]->(b:Entity)
                          WHERE a.id IN $A AND b.id IN $B AND a <> b
                          WITH a, b, collect(DISTINCT v.osis) AS verses
                          RETURN a.id AS a, b.id AS b, verses ORDER BY size(verses) DESC LIMIT 1""",
                       A=ids_a, B=ids_b)
    return rows[0] if rows else None


def graph_answer(q: str, names: list[dict], trans: str) -> dict | None:
    """An exact answer from the graph when the query asks for one: a relation of one person
    ("Dávid fiai", "Mi történt Bételben?"), the verses that name two people together ("Pál és
    Barnabás"), or how two people are related ("Ruth és Dávid kapcsolata")."""
    if not names:
        return None
    words = [fold(w).replace(" ", "") for w in re.findall(r"[^\W\d_]+", q)]
    rels = [REL_WORD[w] for w in words if w in REL_WORD]
    rel = rels[0] if rels else None
    info = entity_info()
    ref = lambda eid: {"id": eid, **{k: info[eid].get(k) for k in ("kind", "name_hu", "name_en", "brief", "verse_count")}}
    verse_list = lambda osis_list, n=12: [{"osis": o, "ref": get_verse_row(o, trans)["ref"], "text": get_verse_row(o, trans)["text"]}
                                         for o in sorted(osis_list, key=verse_sort_key)[:n]]
    if len(names) >= 2 and rel in (None, "relation"):
        ids_a = [c["id"] for c in names[0]["candidates"]]
        ids_b = [c["id"] for c in names[1]["candidates"]]
        together = verses_together(ids_a, ids_b)
        a, b = (together["a"], together["b"]) if together else (ids_a[0], ids_b[0])
        path = None
        if rel == "relation" or info[a]["kind"] == info[b]["kind"] == "person":
            path = family_path(a, b)
            if path and len(path) > 30 and rel != "relation":
                path = None                     # a very distant link is noise unless it was asked for
        return {"type": "pair", "a": ref(a), "b": ref(b),
                "verse_count": len(together["verses"]) if together else 0,
                "verses": verse_list(together["verses"], 60) if together else [],
                "path": path, "asked": rel or "together"}
    if rel and rel != "relation":
        # the name the relation word belongs to; of its meanings, the one that has such relatives
        best = None
        for c in names[0]["candidates"][:6]:
            if rel == "events" and c["kind"] not in ("person", "place"):
                continue
            items = _relatives(c["id"], rel)
            if items and (best is None or len(items) > len(best[1])):
                best = (c["id"], items)
            if best and c is names[0]["candidates"][0] and len(items) > 0:
                break                           # the commonest meaning has them: take it
        if best is None:
            return {"type": "relation", "rel": rel, "subject": ref(names[0]["candidates"][0]["id"]), "items": [],
                    "title": REL_TITLE.get(rel)}
        eid, items = best
        return {"type": "relation", "rel": rel, "subject": ref(eid), "title": REL_TITLE.get(rel),
                "items": [{**r["x"], **{k: v for k, v in r.items() if k != "x"}} for r in items]}
    return None


# ── query router: what kind of question is it? (PLAN_query_router.md) ──
# The query's bge-m3 vector is compared with example questions per type (pipeline/router/examples.json);
# the type with the highest mean similarity of its 3 closest examples wins. No training, no local
# model: vectors come from Workers AI. Used to keep the graph box away from passage questions that
# merely contain names or relation words ("Our Father", "Hol idézi Pál ...").
ROUTER_EXAMPLES = ROOT / "router" / "examples.json"
ROUTER_CACHE = ROOT / "router" / "out" / "embeddings.json"
_ROUTER: dict = {}
_ROUTE_CACHE: dict = {}


def _router_examples():
    if "vecs" not in _ROUTER:
        import numpy as np
        examples = {k: v for k, v in json.loads(ROUTER_EXAMPLES.read_text()).items() if not k.startswith("_")}
        cache = json.loads(ROUTER_CACHE.read_text()) if ROUTER_CACHE.exists() else {}
        missing = [q for qs in examples.values() for q in qs if q not in cache]
        for q in missing:                                   # only new examples are embedded (Workers AI)
            cache[q] = workers_ai_embedding(q)
        if missing:
            ROUTER_CACHE.parent.mkdir(exist_ok=True)
            ROUTER_CACHE.write_text(json.dumps(cache))
        _ROUTER["vecs"] = {k: np.asarray([cache[q] for q in qs], dtype=np.float32) for k, qs in examples.items()}
    return _ROUTER["vecs"]


def route_query(q: str) -> dict | None:
    """{intent, score, margin, scores} or None when Workers AI is not configured (the router never
    loads a local model)."""
    if not os.environ.get("CLOUDFLARE_API_TOKEN") or not q.strip():
        return None
    if q in _ROUTE_CACHE:
        return _ROUTE_CACHE[q]
    import numpy as np
    vecs = _router_examples()
    raw = workers_ai_embedding(q)
    _ROUTE_VEC[q] = raw                                     # kept with the decision, reused for suggestions
    v = np.asarray(raw, dtype=np.float32)
    scores = {k: float(np.sort(m @ v)[-3:].mean()) for k, m in vecs.items()}
    ranked = sorted(scores.items(), key=lambda x: -x[1])
    out = {"intent": ranked[0][0], "score": round(ranked[0][1], 4), "margin": round(ranked[0][1] - ranked[1][1], 4),
           "scores": {k: round(s, 4) for k, s in ranked}}
    if len(_ROUTE_CACHE) > 2000:
        _ROUTE_CACHE.clear()
        _ROUTE_VEC.clear()
        _ROUTE_VEC[q] = raw
    _ROUTE_CACHE[q] = out
    return out


_ROUTE_VEC = {}
SUGGEST_MIN = float(os.environ.get("SUGGEST_MIN", "0.62"))   # measured: 30 of 50 no-name questions get a
# suggestion at this level, 29 of them right; 6 of 198 ordinary passage questions get a stray one
_SUGGEST_Q = """
CALL { CALL db.index.vector.queryNodes('entity_embedding', 200, $v) YIELD node RETURN node
       UNION CALL db.index.vector.queryNodes('entity_embedding_brief', 200, $v) YIELD node RETURN node }
WITH node AS x, vector.similarity.cosine(node.embedding, $v) + vector.similarity.cosine(node.embedding_brief, $v) - 1 AS cos
ORDER BY cos DESC LIMIT 3
RETURN x {.id, .kind, .name_hu, .name_en, .brief, .verse_count, .start_year} AS x, cos"""
# cos = mean cosine of the query with the item's full description and with its one-line description
# (vector.similarity.cosine returns (1 + cosine) / 2). The two indexes only pre-select 200 candidates
# each; the ranking is exact on those - identical to a full scan on the test set, 47 ms instead of 440.


def entity_suggestions(q: str, known: set) -> list[dict]:
    """People, places and events whose DESCRIPTION is close to the query, for questions that do not
    name them ("aki elárulta Jézust" -> Júdás). Needs the query vector route_query() just made."""
    vec = _ROUTE_VEC.get(q)
    if vec is None:
        return []
    out = []
    for r in graph_query(_SUGGEST_Q, v=vec):
        if r["cos"] < SUGGEST_MIN or (out and r["cos"] < out[0]["score"] - 0.03):
            break
        if r["x"]["id"] not in known:
            out.append({**r["x"], "score": round(r["cos"], 3)})
    return out[:2]


def answer_intent(answer: dict | None) -> str | None:
    if not answer:
        return None
    if answer["type"] == "relation":
        return "events" if answer["rel"] == "events" else "relation"
    return "pair"


LONG_SECTION = 24      # a section longer than this is shown around its hit verses, the rest on demand


def passage_verse(osis: str, trans: str) -> dict | None:
    """One verse with its words ({surface, strong}), so every tagged word can be clicked."""
    v_row = get_verse_row(osis, trans)
    if not v_row.get("text"):
        return None
    vid = _osis_to_base_vid(osis)
    al = con.execute("SELECT words FROM verse_alignments WHERE id = ?",
                     (TRANS_ORDS.get(trans, 2) * 100_000_000 + vid,)).fetchone() if vid else None
    return {
        "osis": osis,
        "ref": v_row["ref"],
        "verse_num": int(osis.split(".")[2]),
        "text": v_row["text"],
        "text_plain": v_row["text_plain"],
        "words": mark_names(osis, [{"surface": w[0], "strong": (w[1] if len(w) > 1 and link_ok(w) else None),
                                    "pos": w[2] if len(w) > 2 else None, "_conf": w[4] if len(w) > 4 else None}
                                   for w in (json.loads(al[0]) if al else [])], trans),
    }


def section_osis_list(s_osis: str, e_osis: str, trans: str) -> list[str]:
    """Every verse of a section, in order, across chapter boundaries."""
    base = TRANS_ORDS.get(trans, 2) * 100_000_000
    out = []
    for (row_id,) in con.execute("SELECT id FROM verses WHERE id BETWEEN ? AND ? ORDER BY id",
                                 (base + _osis_to_base_vid(s_osis), base + _osis_to_base_vid(e_osis))):
        rem = row_id % 100_000_000
        out.append(f"{BOOKS_BY_ORD[rem // 1_000_000]['osis']}.{rem % 1_000_000 // 1_000}.{rem % 1_000}")
    return out


def range_label(verses: list[dict]) -> str:
    """'Máté 22:34–40', 'Máté 22:34–23:2' or '1János 1:5–2:11' for the first and last verse given."""
    if not verses:
        return ""
    first, last = verses[0]["ref"], verses[-1]["ref"]
    if first == last:
        return first
    (b1, cv1), (b2, cv2) = first.rsplit(" ", 1), last.rsplit(" ", 1)
    if b1 != b2:
        return f"{first}–{last}"
    return f"{first}–{cv2.split(':')[1] if cv1.split(':')[0] == cv2.split(':')[0] else cv2}"


_NAMED_NAMES = {}


def named_passage_names() -> dict:
    """{passage id: {"hu": first Hungarian name, "en": first English name}} from the curated list."""
    if not _NAMED_NAMES:
        try:
            for p in json.loads((ROOT / "graph/out/named_passages.json").read_text()):
                _NAMED_NAMES[p["id"]] = {"hu": (p["names_hu"] or [None])[0], "en": (p["names_en"] or [None])[0]}
        except Exception as err:
            print(f"named passages: list not readable ({err})", flush=True)
            _NAMED_NAMES["_"] = {}
    return _NAMED_NAMES


def named_passages(trans: str) -> list[dict]:
    """Curated named passages whose name is close enough to the last query to be shown by name
    ("A Hegyi beszéd · Máté 5:1–7:29"), each with its ranges as readable references."""
    out = []
    for t in LAST_TIMINGS.get("title_hits", []):
        if not t["strong"]:
            continue
        names = named_passage_names().get(t["id"], {}).get("hu" if trans != "bsb" else "en")
        ranges = []
        for s_osis, e_osis in t["ranges"]:
            ids = section_osis_list(s_osis, e_osis, trans)
            if ids:
                ranges.append({"start": ids[0], "end": ids[-1], "verses": len(ids),
                               "ref": range_label([get_verse_row(ids[0], trans), get_verse_row(ids[-1], trans)])})
        if ranges:
            out.append({"id": t["id"], "name": names or t["label"],
                        "score": round(t["cos"], 3), "ranges": ranges})
    return out


def build_passages(sorted_verses, verse_details, trans: str, limit: int = 10) -> list[dict]:
    """Turns the fused verse list into reading passages - one result per place in the text.

    * Hit verses that belong to the same section become ONE result: the section, hit verses marked.
    * A verse alone in its section is shown at the level where it scored best: the verse, the verse
      with its neighbours (window), or its whole section (pericope).
    A verse counts as a hit when the verse-level or window-level search found it; verses that are in
    the list only because their whole section matched are part of the passage, not marked.
    Passages are ranked by their best verse."""
    sections: dict[tuple, dict] = {}
    for osis, score in sorted_verses:
        s_osis, e_osis, title = get_pericope_for_osis(osis, trans)
        key = (s_osis, e_osis) if title else (osis, osis)
        sec = sections.setdefault(key, {"start": key[0], "end": key[1], "title": title, "members": []})
        sec["members"].append((osis, score))

    out = []
    for sec in sections.values():                      # insertion order = order of each section's best verse
        if len(out) >= limit:
            break
        members = sec["members"]
        best_osis, best_score = members[0]
        det = verse_details[best_osis]
        by_verse = [o for o, _ in members if "verse" in verse_details[o]["ranks"]      # found as a verse,
                    or verse_details[o].get("named")]                                  # or part of a short named passage
        by_window = [o for o, _ in members if "window" in verse_details[o]["ranks"]]   # found inside a 3-verse window
        text_scores = {k: v for k, v in det["scores"].items() if k != "title"}
        best_level = max(text_scores, key=text_scores.get) if text_scores else "pericope"   # largest contribution
        if len(by_verse) >= 2:
            view, hits = "pericope", set(by_verse)                 # several points in one section -> the section
        elif len(by_verse) == 1:
            view, hits = best_level, {by_verse[0]}
            best_osis = by_verse[0]
        elif by_window:
            nums = sorted(_osis_to_base_vid(o) for o in by_window)
            if nums[-1] - nums[0] > 2:                             # more than one window -> the section
                view, hits = "pericope", set(by_window)
            else:
                view, hits = "window", {best_osis}
        else:
            view, hits = "pericope", set()                         # the section as a whole matched
        if view == "pericope" and not sec["title"]:
            view = "window"

        if view == "verse":
            ids = [best_osis]
        elif view == "window":
            b, c, v = best_osis.split(".")
            ids = [f"{b}.{c}.{n}" for n in range(max(1, int(v) - 1), int(v) + 2)]
        else:
            ids = section_osis_list(sec["start"], sec["end"], trans)
        total = len(ids)
        truncated = False
        if view == "pericope" and total > LONG_SECTION:
            keep = set()
            marks = [i for i, o in enumerate(ids) if o in hits] or [0]
            for i in marks:
                keep.update(range(max(0, i - 2), min(total, i + 3)))
            if not any(o in hits for o in ids):
                keep.update(range(0, min(total, 8)))
            truncated = True
        else:
            keep = set(range(total))

        verses, prev = [], None
        for i, o in enumerate(ids):
            if i not in keep:
                continue
            entry = passage_verse(o, trans)
            if not entry:
                continue
            entry["is_hit"] = o in hits
            entry["gap_before"] = prev is not None and i != prev + 1
            verses.append(entry)
            prev = i
        if not verses:
            continue
        out.append({
            "rank": len(out) + 1,
            "view": view,
            "title": sec["title"],
            "ref": range_label(verses) if not truncated else range_label(
                [get_verse_row(ids[0], trans), get_verse_row(ids[-1], trans)]),
            "translation": trans,
            "anchor_osis": best_osis,
            "total_verses": total,
            "truncated": truncated,
            "score": round(best_score, 4),
            "vector_cosine": round(det["cos"], 3),
            "best_level": best_level,
            "ranks": det["ranks"],
            "hit_count": len(hits & set(ids)),
            "verses": verses,
        })
    return out


def strong_occurrences(con, strong: str, from_osis: str | None = None, limit: int = 20) -> list[dict]:
    """Real concordance for a Strong's number, from strong_index.hits ("Osis:token_pos").
    One row per verse, never the `from` verse itself.
      similarity     cosine between the Strong's TF-IDF vectors (verse_terms) of the verse and the
                     `from` verse; without a `from` verse: the TF-IDF weight of the word in the verse
      identical_form the original word has the same spelling as in the `from` verse"""
    row = con.execute("SELECT hits FROM strong_index WHERE strong = ?", (strong,)).fetchone()
    if not row or not row[0]:
        return []
    by_verse: dict[str, list[int]] = {}
    for h in json.loads(row[0]):
        osis, _, pos = h.partition(":")
        by_verse.setdefault(osis, []).append(int(pos))

    def vid(osis):
        b, c, v = osis.split(".")
        return BOOKS_BY_OSIS[b]["ord"] * 1_000_000 + int(c) * 1_000 + int(v)

    def terms(osis):
        r = con.execute("SELECT terms FROM verse_terms WHERE id = ?", (vid(osis),)).fetchone()
        return json.loads(r[0]) if r and r[0] else {}

    def forms(osis, positions):
        r = con.execute("SELECT tokens FROM verse_tokens WHERE id = ?", (vid(osis),)).fetchone()
        toks = {t[0]: t[2] for t in json.loads(r[0])} if r else {}       # compact: [pos, surface, surface_plain, ...]
        return {toks[p] for p in positions if p in toks}

    src_terms, src_forms = {}, set()
    if from_osis and from_osis.split(".")[0] in BOOKS_BY_OSIS and from_osis.count(".") == 2:
        src_terms = terms(from_osis)
        src_forms = forms(from_osis, by_verse.get(from_osis, []))
    src_norm = sum(w * w for w in src_terms.values()) ** 0.5

    out = []
    for osis, positions in by_verse.items():
        if osis == from_osis:
            continue
        t = terms(osis)
        if src_norm:
            norm = sum(w * w for w in t.values()) ** 0.5
            sim = sum(w * t.get(k, 0.0) for k, w in src_terms.items()) / (src_norm * norm) if norm else 0.0
        else:
            sim = t.get(strong, 0.0)
        out.append((sim, osis, positions))
    out.sort(key=lambda x: (-x[0], vid(x[1])))
    return [{"osis": osis, "similarity": round(sim, 3),
             "identical_form": bool(src_forms and forms(osis, positions) & src_forms)}
            for sim, osis, positions in out[:limit]]


CLEAN_GLOSSES = {
    # Pronouns & function words
    "G4771": "te, ti (tiéd, nektek, titeket)",
    "G1473": "én, mi (enyém, nekem, engem)",
    "G3588": "a, az (névelő / mutató névmás)",
    "G2532": "és, is, szintén",
    "G846": "ő, ők (az, azok, önmaga)",
    "G1161": "pedig, de, viszont, és",
    "G1722": "-ban, -ben, -on, -en, között",
    "G1510": "van, létezik, lenni",
    "G3165": "engem, nekem",
    "G3756": "nem, nincs (tagadószó)",
    "G3361": "ne, nem, nehogy (tiltószó)",
    "G3366": "se, sem, se nem",
    "G2531": "amint, ahogy, mint, miképpen",
    "G1699": "enyém, sajátom, az én ...-m",
    "G1515": "békesség, béke",
    "G863": "elhagy, megbocsát, elbocsát, elenged",
    "G1325": "ad, átad, juttat, enged",
    "G2889": "világ, mindenség, ékesség",
    "G5015": "megzavar, felkavar, nyugtalanít",
    "G1168": "fél, retteg, megrémül, aggódik",
    "G2588": "szív, belső ember, érzés, akarat",
    "G2316": "Isten",
    "G2424": "Jézus",
    "G5547": "Krisztus (Felkent, Messiás)",
    "G3056": "ige, szó, beszéd, értelem",
    "G2222": "élet",
    "G5457": "világosság, fény",
    "G4102": "hit, bizalom, hűség",
    "G26": "szeretet (önfeláldozó szeretet)",
    "G25": "szeret",
    "G4151": "Lélek, szellem, lehelet",
    "G40": "szent, elkülönített, tisztelt",
    "G3772": "menny, ég",
    "G1093": "föld, vidék, talaj",
    "G3962": "Atya",
    "G5207": "Fiú",
    # Hebrew core
    "H853": "[tárgyrag / határozott tárgy jelölő]",
    "H3068": "ÚR, Jahve (az Örökkévaló)",
    "H430": "Isten (Elohim)",
    "H7225": "kezdet, első, zsenge",
    "H1254": "teremt (isteni alkotás)",
    "H8064": "egek, mennybolt",
    "H776": "föld, ország, terület",
    "H1961": "lesz, válik valamivé, történik",
    "H559": "mond, szól, beszél",
    "H216": "világosság, fény",
    "H5921": "rajta, felette, ellen, felül",
    "H413": "felé, -hoz, -hez, -höz",
    "H834": "aki, ami, amely",
    "H3605": "minden, egész, összes",
    "H3808": "nem (tagadás)",
    "H1121": "fia, fiai, sarj",
    "H3588": "mert, hogy, bizony",
    "H3478": "Izráel",
    "H4428": "király, uralkodó",
    "H3117": "nap (időszak / 24 óra)",
    "H6440": "arc, tekintet, színe előtt",
    "H1004": "ház, család, templom",
    "H5414": "ad, helyez, tesz",
    "H1931": "ő, az (személyes névmás)",
    "H7965": "békesség, teljesség, jólét (salóm)"
}


# ---------------------------------------------------------------------------------------------
# Reference search ("Ján 3,16-18", "John 3:16", "Jn 3.12,1-20") and heading search ("hegyi beszéd")
# ---------------------------------------------------------------------------------------------
import unicodedata


def fold(text: str) -> str:
    """Lower-case, accent-free form used to compare what a person typed with book / heading names."""
    t = unicodedata.normalize("NFD", text.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]+", " ", t.replace("ő", "o").replace("ű", "u")).strip()


BOOK_ALIASES: dict[str, str] = {}          # folded name without spaces -> osis
for _b in BOOKS_BY_ORD.values():
    for _n in (_b["name_hu"], _b["name_en"], _b["osis"]):
        BOOK_ALIASES[fold(_n).replace(" ", "")] = _b["osis"]
# short forms: Hungarian (Károli / RUF style) and English (SBL / common)
_SHORT = {
    "Gen": "1Móz Gen Gn", "Exod": "2Móz Ex Exo", "Lev": "3Móz Lev Lv", "Num": "4Móz Num Nm", "Deut": "5Móz Deut Dt",
    "Josh": "Józs Josh Jos", "Judg": "Bír Judg Jdg", "Ruth": "Ruth Rut Rt", "1Sam": "1Sám 1Sam 1Sa", "2Sam": "2Sám 2Sam 2Sa",
    "1Kgs": "1Kir 1Kgs 1Ki", "2Kgs": "2Kir 2Kgs 2Ki", "1Chr": "1Krón 1Chr 1Ch", "2Chr": "2Krón 2Chr 2Ch", "Ezra": "Ezsd Ezra Ezr",
    "Neh": "Neh", "Esth": "Eszt Esth Est", "Job": "Jób Job", "Ps": "Zsolt Zs Ps Psa Pss", "Prov": "Péld Prov Pr",
    "Eccl": "Préd Eccl Ecc Qoh", "Song": "Én Énekek Song SoS Cant", "Isa": "Ézs Isa Is", "Jer": "Jer", "Lam": "Siral Lam",
    "Ezek": "Ez Ezék Ezek Eze", "Dan": "Dán Dan Dn", "Hos": "Hós Hos", "Joel": "Jóel Joel Jl", "Amos": "Ám Amos Am",
    "Obad": "Abd Obad Ob", "Jonah": "Jón Jonah Jon", "Mic": "Mik Mic Mi", "Nah": "Náh Nah Na", "Hab": "Hab",
    "Zeph": "Zof Zeph Zep", "Hag": "Hag", "Zech": "Zak Zech Zec", "Mal": "Mal",
    "Matt": "Mt Mát Matt Mat", "Mark": "Mk Már Mark Mar", "Luke": "Lk Luk Luke Luc", "John": "Jn Ján Jan John Joh",
    "Acts": "ApCsel Csel Acts Act Ap", "Rom": "Róm Rom Ro", "1Cor": "1Kor 1Cor 1Co", "2Cor": "2Kor 2Cor 2Co",
    "Gal": "Gal Ga", "Eph": "Ef Eph", "Phil": "Fil Phil Php", "Col": "Kol Col", "1Thess": "1Thessz 1Thess 1Th 1Tessz",
    "2Thess": "2Thessz 2Thess 2Th 2Tessz", "1Tim": "1Tim 1Ti", "2Tim": "2Tim 2Ti", "Titus": "Tit Titus", "Phlm": "Filem Phlm Phm",
    "Heb": "Zsid Heb", "Jas": "Jak Jas Jm", "1Pet": "1Pét 1Pt 1Pet 1Pe", "2Pet": "2Pét 2Pt 2Pet 2Pe",
    "1John": "1Ján 1Jn 1John 1Jo", "2John": "2Ján 2Jn 2John", "3John": "3Ján 3Jn 3John", "Jude": "Júd Jude Jud",
    "Rev": "Jel Rev Re Apoc",
}
for _osis, _names in _SHORT.items():
    for _n in _names.split():
        BOOK_ALIASES[fold(_n).replace(" ", "")] = _osis
_ALIAS_KEYS = sorted(BOOK_ALIASES, key=len, reverse=True)


def resolve_book(name: str) -> str | None:
    """Exact folded name, else the unique book whose folded name starts with what was typed (3+ letters)."""
    key = fold(name).replace(" ", "")
    if not key:
        return None
    if key in BOOK_ALIASES:
        return BOOK_ALIASES[key]
    if len(key) >= 3:
        found = {BOOK_ALIASES[k] for k in _ALIAS_KEYS if k.startswith(key)}
        if len(found) == 1:
            return found.pop()
    return None


def chapter_verse_count(book_osis: str, ch: int, trans: str) -> int:
    base = TRANS_ORDS.get(trans, 2) * 100_000_000 + BOOKS_BY_OSIS[book_osis]["ord"] * 1_000_000 + ch * 1_000
    r = con.execute("SELECT MAX(id) FROM verses WHERE id BETWEEN ? AND ?", (base + 1, base + 999)).fetchone()
    return (r[0] - base) if r and r[0] else 0


def chapter_count(book_osis: str, trans: str) -> int:
    base = TRANS_ORDS.get(trans, 2) * 100_000_000 + BOOKS_BY_OSIS[book_osis]["ord"] * 1_000_000
    r = con.execute("SELECT MAX(id) FROM verses WHERE id BETWEEN ? AND ?", (base + 1_000, base + 999_999)).fetchone()
    return ((r[0] - base) // 1_000) if r and r[0] else 0


REF_RE = re.compile(r"^\s*((?:[1-3]\s*\.?\s*)?[A-Za-zÁÉÍÓÖŐÚÜŰáéíóöőúüű]+\.?(?:\s+[A-Za-zÁÉÍÓÖŐÚÜŰáéíóöőúüű]+)?)\s*(\d.*)?$")


def parse_reference(q: str, trans: str):
    """Returns (book_osis, [(chapter, v_from, v_to)], label) or None when the query is not a reference.
    Accepted: 'Ján 3', 'Ján 3,16', 'Ján 3,16-18', 'John 3:16-18', 'Jn 3.12,1-20', 'Ján 3,16; 4,1-5', 'Ján 3-4'.
    After a chapter separator (, . :) the numbers are verses; further comma items are more verses of the
    same chapter; ';' starts a new chapter reference."""
    m = REF_RE.match(q)
    if not m:
        return None
    book = resolve_book(m.group(1))
    rest = (m.group(2) or "").strip()
    if not book or not rest:
        return None
    ranges, cur_ch = [], None
    for part in [p for p in re.split(r"\s*;\s*", rest) if p]:
        cm = re.match(r"^(\d+)(?:\s*-\s*(\d+)\s*$|\s*[,.:]\s*(.+)$|\s*$)", part)
        if not cm:
            return None
        ch = int(cm.group(1))
        if cm.group(2):                                    # chapter range
            ranges += [(c, 1, 999) for c in range(ch, min(int(cm.group(2)), ch + 30) + 1)]
            cur_ch = None
            continue
        if not cm.group(3):                                # whole chapter, or (after 'C,V') a bare verse
            if cur_ch is not None and ranges:
                ranges.append((cur_ch, ch, ch))
            else:
                ranges.append((ch, 1, 999))
                cur_ch = None
            continue
        cur_ch = ch
        for item in re.split(r"\s*,\s*", cm.group(3)):
            vm = re.match(r"^(\d+)(?:\s*-\s*(\d+))?$", item)
            if not vm:
                return None
            v1 = int(vm.group(1))
            ranges.append((ch, v1, int(vm.group(2) or v1)))
    if not ranges:
        return None
    return book, ranges


def reference_passages(q: str, trans: str, cap: int = 150):
    """Passages for a typed reference, or None when q is not one. One passage per chapter."""
    parsed = parse_reference(q, trans)
    if not parsed:
        return None
    book, ranges = parsed
    per_ch: dict[int, list[tuple[int, int]]] = {}
    for ch, v1, v2 in ranges:
        per_ch.setdefault(ch, []).append((v1, v2))
    out, shown = [], 0
    for ch, spans in per_ch.items():
        last = chapter_verse_count(book, ch, trans)
        if not last:
            continue
        wanted = sorted({v for v1, v2 in spans for v in range(v1, min(v2, last) + 1)})
        if not wanted:
            continue
        wanted = wanted[: max(0, cap - shown)]
        if not wanted:
            break
        verses, prev = [], None
        for v in wanted:
            e = passage_verse(f"{book}.{ch}.{v}", trans)
            if not e:
                continue
            e["is_hit"], e["gap_before"] = False, prev is not None and v != prev + 1
            verses.append(e)
            prev = v
        shown += len(verses)
        if verses:
            out.append({"rank": len(out) + 1, "view": "verse" if len(verses) == 1 else "window",
                        "title": get_pericope_for_osis(verses[0]["osis"], trans)[2], "ref": range_label(verses),
                        "translation": trans, "anchor_osis": verses[0]["osis"], "total_verses": len(verses),
                        "truncated": False, "score": 1.0, "hit_count": len(verses), "verses": verses,
                        "match": "reference"})
    return out or None


class LocalAPIHandler(BaseHTTPRequestHandler):
    def send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Max-Age", "86400")
        self.send_header("x-v2-cache", "off")          # same header as the Worker; this server has no cache

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_cors_headers()
        self.end_headers()

    def send_json(self, data, status=200):
        add_hungarian(data)
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            return self._do_GET()
        except BadRequest as e:
            return self.send_json({"error": str(e)}, status=400)

    def do_POST(self):
        try:
            return self._do_POST()
        except BadRequest as e:
            return self.send_json({"error": str(e)}, status=400)

    def _do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        # GET /v2/read/{book}/{chapter}?translation=rk2011  - a whole chapter for the reader
        m_read = re.match(r"^/v2/read/([A-Za-z0-9]+)(?:/(\d+))?$", path)
        if m_read:
            book = m_read.group(1)
            trans = request_translation(parsed.query)
            if book not in BOOKS_BY_OSIS:
                return self.send_json({"error": f"Unknown book {book}"}, status=404)
            n_ch = chapter_count(book, trans)
            b = BOOKS_BY_OSIS[book]
            if not m_read.group(2):
                return self.send_json({"book": b, "chapters": n_ch,
                                       "verse_counts": [chapter_verse_count(book, c, trans) for c in range(1, n_ch + 1)]})
            ch = int(m_read.group(2))
            last = chapter_verse_count(book, ch, trans)
            if not last:
                return self.send_json({"error": f"{book} {ch} not found"}, status=404)
            verses = [e for e in (passage_verse(f"{book}.{ch}.{v}", trans) for v in range(1, last + 1)) if e]
            for e in verses:
                e["title"] = get_pericope_for_osis(e["osis"], trans)[2]
            return self.send_json({"book": b, "chapter": ch, "chapters": n_ch, "translation": trans, "verses": verses})

        # GET /v2/translations
        if path == "/v2/translations":
            rows = con.execute("SELECT id, ord, lang, name, license, has_words FROM translations ORDER BY ord").fetchall()
            items = [{"id": r[0], "ord": r[1], "lang": r[2], "name": r[3], "license": r[4], "has_words": bool(r[5])} for r in rows
                     if not V2_TRANSLATIONS or r[0] in V2_TRANSLATIONS]
            return self.send_json(items)

        # GET /v2/books
        if path == "/v2/books":
            return self.send_json(list(BOOKS_BY_ORD.values()))

        # GET /v2/eval/questions
        if path == "/v2/eval/questions":
            rows = con.execute("SELECT id, lang, tag, question, category, expected, primary_verses, answer_groups, status FROM eval_questions").fetchall()
            items = []
            for r in rows:
                items.append({
                    "id": r[0],
                    "lang": r[1],
                    "scope": r[2],
                    "query": r[3],
                    "category": r[4],
                    "expected_verses": [v.strip() for v in (r[5] or "").split(";") if v.strip()],
                    "primary_verses": [v.strip() for v in (r[6] or "").split(";") if v.strip()],
                    "related_verses": [v.strip() for v in (r[5] or "").split(";") if v.strip() and v.strip() not in (r[6] or "").split(";")],
                    "status": r[8] or "pending",
                    "note": ""
                })
            return self.send_json(items)

        # GET /v2/words/{strong}
        m_word = re.match(r"^/v2/words/([A-Za-z0-9]+)$", path)
        if m_word:
            strong = m_word.group(1).upper()
            row_lex = con.execute(
                "SELECT lemma, translit, translit_alt, gloss_en, def_en, gloss_hu, gloss_hu_source FROM lexicon WHERE strong = ?",
                (strong,)
            ).fetchone()
            row_idx = con.execute(
                "SELECT occurrences, verse_count, by_book FROM strong_index WHERE strong = ?",
                (strong,)
            ).fetchone()

            if not row_lex:
                return self.send_json({"error": f"Strong code {strong} not found"}, status=404)

            by_book = json.loads(row_idx[2]) if row_idx and row_idx[2] else {}
            pos_label = "Héber szó" if strong.startswith("H") else "Görög szó"

            # gloss_hu_source: "llm" = machine-translated gloss, "aligned" = the words RK2011 uses for
            # this Strong's number (from the word alignment). Both are machine-made; the hand-written
            # CLEAN_GLOSSES are not.
            if strong in CLEAN_GLOSSES:
                gloss_hu = CLEAN_GLOSSES[strong]
                is_machine = False
            else:
                gloss_hu = row_lex[5] or hu_text(row_lex[3]) or ""     # no stored gloss: the translated English gloss
                is_machine = bool(gloss_hu) and row_lex[6] != "reviewed"   # a person checked "reviewed" entries

            res = {
                "strong": strong,
                "lemma": row_lex[0],
                "translit": row_lex[1] or row_lex[2] or "",
                "pos": pos_label,
                "gloss_en": row_lex[3] or "",
                "definition_en": format_definition(row_lex[4]),
                "descriptions": descriptions_for("word", strong),
                "here": word_in_verse(strong, query.get("osis", [""])[0],
                                      int(query["pos"][0]) if query.get("pos", [""])[0].isdigit() else None)
                if query.get("osis", [""])[0] else None,
                "renderings": renderings_of(strong),
                "gloss_hu": gloss_hu,
                "gloss_hu_source": None if strong in CLEAN_GLOSSES else row_lex[6],   # "llm" | "aligned"
                "definition_hu": format_definition(hu_text(row_lex[4]) or ""),   # machine translation of def_en, when done
                "is_machine_hu": is_machine,
                "total_occurrences": row_idx[0] if row_idx else 0,
                "total_verses": row_idx[1] if row_idx else 0,
                "distribution_by_book": by_book
            }
            return self.send_json(res)

        # GET /v2/words/{strong}/occurrences?from={osis}&sort=similarity
        m_occ = re.match(r"^/v2/words/([A-Za-z0-9]+)/occurrences$", path)
        if m_occ:
            strong = m_occ.group(1).upper()
            from_osis = query.get("from", [None])[0]
            trans = request_translation(parsed.query)
            occurrences = []
            for idx, o in enumerate(strong_occurrences(con, strong, from_osis)):
                v_row = get_verse_row(o["osis"], trans)
                occurrences.append({
                    "osis": o["osis"],
                    "ref": v_row["ref"],
                    "translation": trans,
                    "text": v_row["text"],
                    "identical_form": o["identical_form"],
                    "similarity_rank": idx + 1,
                    "similarity_score": o["similarity"],
                })

            return self.send_json(occurrences)

        # GET /v2/verses/{osis}/context?scope=window|pericope&translation=rk2011
        m_vcontext = re.match(r"^/v2/verses/([A-Za-z0-9\.]+)/context$", path)
        if m_vcontext:
            osis = m_vcontext.group(1)
            scope = query.get("scope", ["window"])[0].lower()
            trans = request_translation(parsed.query)
            t_ord = TRANS_ORDS.get(trans, 2)
            parts = osis.split(".")
            b_osis, ch_str, v_str = parts[0], parts[1], parts[2]
            ch = int(ch_str)
            target_v = int(v_str)

            title = None
            span = None
            verses = []

            def verse_entry(cur_osis, v_num):
                entry = passage_verse(cur_osis, trans)
                if entry:
                    entry["is_target"] = cur_osis == osis
                return entry

            if scope == "pericope":
                # The whole section under the same heading, exactly as the translation prints it:
                # no length cap, and it may run across a chapter boundary (32 RK2011 headings do).
                s_osis, e_osis, title = get_pericope_for_osis(osis, trans)
                lo, hi = _osis_to_base_vid(s_osis), _osis_to_base_vid(e_osis or s_osis)
                base = t_ord * 100_000_000
                for (row_id,) in con.execute("SELECT id FROM verses WHERE id BETWEEN ? AND ? ORDER BY id",
                                             (base + lo, base + hi)).fetchall():
                    rem = row_id % 100_000_000
                    b_info = BOOKS_BY_ORD.get(rem // 1_000_000, {})
                    cur_osis = f"{b_info.get('osis')}.{rem % 1_000_000 // 1_000}.{rem % 1_000}"
                    entry = verse_entry(cur_osis, rem % 1_000)
                    if entry:
                        verses.append(entry)
                span = {"start": s_osis, "end": e_osis or s_osis, "count": len(verses)}
            else:
                # window: the hit and one verse on each side
                for v in range(max(1, target_v - 1), target_v + 2):
                    entry = verse_entry(f"{b_osis}.{ch}.{v}", v)
                    if entry:
                        verses.append(entry)

            return self.send_json({
                "target_osis": osis,
                "scope": scope,
                "translation": trans,
                "title": title or get_verse_row(osis, trans).get("pericope_title"),
                "range": span,
                "verses": verses
            })

        # GET /v2/verses/{osis}/words?translation=rk2011
        m_vwords = re.match(r"^/v2/verses/([A-Za-z0-9\.]+)/words$", path)
        if m_vwords:
            osis = m_vwords.group(1)
            trans = request_translation(parsed.query)
            t_ord = TRANS_ORDS.get(trans, 2)

            parts = osis.split(".")
            b_ord = BOOKS_BY_OSIS.get(parts[0], {}).get("ord", 40)
            ch = int(parts[1]) if len(parts) > 1 else 1
            v = int(parts[2]) if len(parts) > 2 else 1

            align_id = t_ord * 100_000_000 + b_ord * 1_000_000 + ch * 1_000 + v
            row_align = con.execute("SELECT words FROM verse_alignments WHERE id = ?", (align_id,)).fetchone()

            v_row = get_verse_row(osis, trans)
            words = []

            # For the interlinear view: the original-language word of every link (verse_tokens) and, for
            # a Hungarian text, the English words the BSB itself uses for that same original word.
            orig_by_pos = {}
            row_vt0 = con.execute("SELECT tokens FROM verse_tokens WHERE id = ?",
                                  (b_ord * 1_000_000 + ch * 1_000 + v,)).fetchone()
            if row_vt0:
                for t in json.loads(row_vt0[0]):                    # [pos, surface, surface_plain, lemma, strong, morph, translit, gloss]
                    orig_by_pos[t[0]] = {"surface": t[1].strip(".,;:·׃ \u2019\u201d\u201c"), "translit": t[6]}
            bsb_by_pos: dict[int, list[str]] = {}
            if trans not in ("bsb", "kjv"):
                bsb_row = con.execute("SELECT words FROM verse_alignments WHERE id = ?",
                                      (TRANS_ORDS["bsb"] * 100_000_000 + b_ord * 1_000_000 + ch * 1_000 + v,)).fetchone()
                for bw in (json.loads(bsb_row[0]) if bsb_row else []):
                    if len(bw) > 2 and bw[2] is not None:
                        word = re.sub(r"^[^\w]+|[^\w]+$", "", bw[0])
                        if word:
                            bsb_by_pos.setdefault(bw[2], []).append(word)

            if row_align:
                # Format: [["Kezdetben","H7225",1,"m_proj",0.93], ...]
                raw_words = json.loads(row_align[0])
                for idx, w in enumerate(raw_words):
                    surface = w[0]
                    strong = w[1] if len(w) > 1 and w[1] and link_ok(w) else None   # weak machine links are hidden
                    conf = w[4] if len(w) > 4 else None                    # untagged words carry none
                    
                    # Fetch lemma & translit from lexicon if strong exists
                    lemma = None
                    translit = None
                    morph = None
                    gloss = None
                    src = w[3] if len(w) > 3 and isinstance(w[3], str) else "m"
                    is_mach = bool(strong) and src != "bsb"                 # "bsb" = the BSB's own tag

                    if strong:
                        if strong in CLEAN_GLOSSES:
                            gloss = CLEAN_GLOSSES[strong]
                        row_l = con.execute("SELECT lemma, translit, gloss_en, gloss_hu FROM lexicon WHERE strong = ?", (strong,)).fetchone()
                        if row_l:
                            lemma = row_l[0]
                            translit = row_l[1]
                            if not gloss:
                                gloss = row_l[3] or row_l[2]

                    words.append({
                        "pos": idx,
                        "token_pos": w[2] if len(w) > 2 else None,
                        "orig": orig_by_pos.get(w[2]) if len(w) > 2 and w[2] is not None else None,
                        "en": " ".join(bsb_by_pos.get(w[2], [])) if len(w) > 2 and w[2] is not None else "",
                        "surface": surface,
                        "surface_plain": surface,
                        "lemma": lemma,
                        "strong": strong,
                        "morph": morph,
                        "translit": translit,
                        "gloss": gloss,
                        "is_machine": is_mach,
                        "confidence": conf
                    })
            else:
                # Try original verse_tokens
                token_id = b_ord * 1_000_000 + ch * 1_000 + v
                row_vt = con.execute("SELECT tokens FROM verse_tokens WHERE id = ?", (token_id,)).fetchone()
                if row_vt:
                    raw_tokens = json.loads(row_vt[0])
                    for t in raw_tokens:
                        # [pos, surface, surface_plain, lemma, strong, morph, translit, gloss]
                        words.append({
                            "pos": t[0],
                            "surface": t[1],
                            "surface_plain": t[2],
                            "lemma": t[3],
                            "strong": t[4],
                            "morph": t[5],
                            "translit": t[6],
                            "gloss": t[7],
                            "is_machine": False,
                            "confidence": 1.0
                        })

            return self.send_json({**v_row, "words": mark_names(osis, words, trans)})

        # GET /v2/related?osis=Mark.12.30,Mark.12.31&exclude=Mark.12.29&translation=rk2011&limit=5
        if path == "/v2/related":
            trans = request_translation(parsed.query)
            split = lambda key: [o for o in query.get(key, [""])[0].split(",") if re.fullmatch(r"[1-3]?[A-Za-z]+\.\d+\.\d+", o)]
            sources = split("osis")[:40]
            if not sources:
                return self.send_json({"error": "osis is required (comma-separated OSIS ids)"}, status=400)
            limit = min(20, int(query.get("limit", ["5"])[0])) if query.get("limit", ["5"])[0].isdigit() else 5
            try:
                items = related_passages(sources, split("exclude")[:200], trans, limit)
            except GraphUnavailable as err:
                return self.send_json({"error": str(err)}, status=503)
            return self.send_json({"source": "OpenBible.info cross references (CC BY 4.0)", "items": items})

        # GET /v2/names?q=Jakab+és+Bétel&translation=rk2011  - the names in a query and whom/what each can mean
        if path == "/v2/names":
            trans = request_translation(parsed.query)
            q_names = query.get("q", [""])[0][:300]
            try:
                found = find_names(q_names, trans)
                answer = graph_answer(q_names, found, trans)
                try:
                    route = route_query(q_names)            # always: the page shows what was recognised
                except Exception as err:                    # Workers AI down: the rules decide, as before
                    print(f"router: {err}", flush=True)
                    route = None
                # the graph box only when the router agrees that the question asks for it
                # (measured: wrong boxes on benchmark passage questions 51/198 -> 2/198).
                # `graph_answer` is the rules' answer regardless, for a person who switches to the graph.
                held_back = bool(route and answer and route["intent"] != answer_intent(answer))
                try:
                    suggestions = entity_suggestions(q_names, {c["id"] for n in found for c in n["candidates"]})
                except GraphUnavailable as err:             # no vectors in the graph (after a reload): none
                    print(f"suggestions: {err}", flush=True)
                    suggestions = []
                return self.send_json({"names": found, "answer": None if held_back else answer,
                                       "suggestions": suggestions,
                                       "graph_answer": answer, "route": route, "answer_held_back": held_back})
            except GraphUnavailable as err:
                return self.send_json({"error": str(err)}, status=503)

        # GET /v2/entities/{id}?translation=rk2011&osis=Ruth.4.17   (id is URL-encoded, e.g. David@1Sa.16.13-Rev=H1732)
        m_ent = re.match(r"^/v2/entities/(.+)$", path)
        if m_ent:
            trans = request_translation(parsed.query)
            try:
                num = lambda k, d: int(query.get(k, [d])[0]) if str(query.get(k, [d])[0]).isdigit() else d
                details = entity_details(unquote(m_ent.group(1)), trans, query.get("osis", [None])[0],
                                         num("vfrom", 0), num("vn", 12))
            except GraphUnavailable as err:
                return self.send_json({"error": str(err)}, status=503)
            if not details:
                return self.send_json({"error": "Entity not found"}, status=404)
            return self.send_json(details)

        return self.send_json({"error": "Endpoint not found"}, status=404)

    def _do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path != "/v2/search":
            return self.send_json({"error": "Endpoint not found"}, status=404)

        length = int(self.headers.get("Content-Length", 0))
        body_bytes = self.rfile.read(length)
        if V2_TRANSLATIONS:
            body = strict_search_body(body_bytes)
        else:
            body = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}

        query_str = body.get("q", "").strip()
        lang = body.get("lang", "hu")

        t0 = time.time()
        cpu0 = time.process_time()
        LAST_TIMINGS.clear()

        fusion = body.get("fusion") or {}
        weights = {"verse": float(fusion.get("verse_weight", 0.50)),
                   "window": float(fusion.get("window_weight", 0.25)),
                   "pericope": float(fusion.get("pericope_weight", 0.25))}
        text_trans = "rk2011" if lang == "hu" else "bsb"
        hits = []
        passages = []

        # A Strong's number anywhere in the query -> concordance. Everything else -> vector search.
        # There is no other route: if the vector search cannot run, the request fails with an error
        # instead of answering from a stored benchmark run or a keyword match with invented scores.
        m_s = re.search(r"\b([GH]\d{1,5})\b", query_str, re.IGNORECASE)
        ref_passages = reference_passages(query_str, text_trans) if query_str and not m_s else None
        if ref_passages:
            route = "reference"
            route_reason = "Igehely → a megadott versek"
            passages = ref_passages
            hits = [{"verse": get_verse_row(v["osis"], text_trans), "rank": i + 1, "score": 1.0}
                    for i, v in enumerate(ref_passages[0]["verses"][:10])]
        elif m_s:
            strong = m_s.group(1).upper()
            route = "lexicon"
            route_reason = f"Strong-szám ({strong}) → konkordancia, a szó TF-IDF súlya szerint rendezve"
            for idx, o in enumerate(strong_occurrences(con, strong, None, limit=10)):
                v_row = get_verse_row(o["osis"], text_trans)
                hits.append({"verse": v_row, "rank": idx + 1, "score": o["similarity"],
                             "pericope_title": v_row["pericope_title"]})
                entry = passage_verse(o["osis"], text_trans)
                if entry:
                    entry["is_hit"], entry["gap_before"] = True, False
                    passages.append({"rank": len(passages) + 1, "view": "verse", "title": v_row["pericope_title"],
                                     "ref": v_row["ref"], "translation": text_trans, "anchor_osis": o["osis"],
                                     "total_verses": 1, "truncated": False, "score": o["similarity"],
                                     "hit_count": 1, "verses": [entry]})
        else:
            route = "vector"
            route_reason = "Vektoros keresés három szinten (vers + ablak + perikópa), súlyozott RRF fúzióval"
            if not query_str:
                return self.send_json({"error": "Üres keresés."}, status=400)
            if not (QDRANT_URL and QDRANT_API_KEY):
                return self.send_json({"error": "A vektoros index nincs beállítva (QDRANT_URL / QDRANT_API_KEY hiányzik)."}, status=503)
            try:
                sorted_verses, verse_details = search_qdrant_rrf(
                    query_str, lang=lang,
                    fusion={"verse_weight": weights["verse"], "window_weight": weights["window"],
                            "pericope_weight": weights["pericope"]})
            except Exception as e:
                print(f"Error in search_qdrant_rrf: {e}")
                return self.send_json({"error": f"A vektoros keresés nem sikerült: {e}"}, status=503)
            if not sorted_verses:
                return self.send_json({"error": "A vektoros index nem adott találatot (Qdrant hiba vagy üres válasz)."}, status=503)
            passages = build_passages(sorted_verses, verse_details, text_trans)
            for idx, (osis, score) in enumerate(sorted_verses[:10]):
                v_row = get_verse_row(osis, text_trans)
                v_det = verse_details[osis]
                ranks, scores = v_det["ranks"], v_det["scores"]
                hits.append({
                    "verse": v_row,
                    "rank": idx + 1,
                    "score": round(score, 4),
                    "vector_cosine": round(v_det["cos"], 3),
                    "pericope_title": v_det.get("heading") or v_row["pericope_title"],
                    "rrf_breakdown": {
                        "verse_score": round(scores.get("verse", 0.0), 4),
                        "window_score": round(scores.get("window", 0.0), 4),
                        "pericope_score": round(scores.get("pericope", 0.0), 4),
                        "title_score": round(scores.get("title", 0.0), 4),
                        "verse_rank": ranks.get("verse"),
                        "window_rank": ranks.get("window"),
                        "pericope_rank": ranks.get("pericope"),
                    },
                })

        # Timings measured in this process. "d1" = everything that is not embedding or Qdrant
        # (the local SQLite lookups and the fusion arithmetic).
        total_ms = (time.time() - t0) * 1000
        embed_ms = LAST_TIMINGS.get("embed_ms", 0)
        qdrant_ms = LAST_TIMINGS.get("qdrant_ms", 0)
        vector_route = route == "vector"
        sermons = sermon_recommendations(LAST_TIMINGS.get("q_vec")) if vector_route else []

        return self.send_json({
            "sermon_recommendations": sermons,
            "query": query_str,
            "route": route,
            "route_reason": route_reason,
            "model": "bge-m3",
            "lang": lang,
            "total_hits": len(hits),
            "hits": hits,
            "passages": passages,
            "named_passages": named_passages(text_trans) if vector_route else [],
            "debug": {
                "embed_time_ms": embed_ms,
                "qdrant_time_ms": qdrant_ms,
                "d1_time_ms": round(max(0.0, total_ms - embed_ms - qdrant_ms), 1),
                "cpu_time_ms": round((time.process_time() - cpu0) * 1000, 1),
                "dimensions": 1024,
                "embedder": LAST_TIMINGS.get("embedder"),
                "fusion_weights": weights if vector_route else None,
                "title_weight": TITLE_WEIGHT if vector_route else None,
                "title_source": LAST_TIMINGS.get("title_source"),
                "sermon_time_ms": LAST_TIMINGS.get("sermon_ms"),
                "sermon_min_cos": SERMON_MIN_COS if vector_route else None,
                "title_hits": [{"kind": t["kind"], "label": t["label"], "cos": round(t["cos"], 3)}
                               for t in LAST_TIMINGS.get("title_hits", [])] if vector_route else [],
                "retrieval_counts": {
                    "verse": QDRANT_LIMIT if vector_route else 0,
                    "window": QDRANT_LIMIT if vector_route else 0,
                    "pericope": QDRANT_LIMIT if vector_route else 0
                },
            }
        })


def main():
    try:
        server = HTTPServer(("127.0.0.1", PORT), LocalAPIHandler)
    except OSError as e:
        if e.errno != 48 and e.errno != 98:          # not "address already in use" (macOS / Linux)
            raise
        sys.exit(f"Port {PORT} is already in use: another local_api.py is still running.\n"
                 f"Stop it first (Ctrl+C in its terminal, or:  kill $(lsof -t -iTCP:{PORT} -sTCP:LISTEN) ), "
                 f"then start this again.")
    # the graph's name tables are read once here (about 3 s), so the first search does not wait for them
    try:
        t = time.time()
        entity_info()
        name_forms("rk2011")
        # Neo4j compiles each query shape on first use (1-7 s); run every shape once now
        for q in ("Dávid fiai", "Dávid feleségei", "Salamon anyja", "Mózes testvérei", "Ábrahám leszármazottai",
                  "Jézus ősei", "Mi történt Bételben?", "Péter eseményei", "Pál és Barnabás", "Ruth és Dávid kapcsolata"):
            graph_answer(q, find_names(q, "rk2011"), "rk2011")
        related_passages(["John.3.16"], [], "rk2011")
        try:
            route_query("Dávid fiai")                       # loads the router's example vectors
        except Exception as err:
            print(f"router: not available ({err})", flush=True)
        entity_details("David@Rut.4.17-Rev=H1732", "rk2011")
        print(f"graph: name index ready in {time.time() - t:.1f} s", flush=True)
    except GraphUnavailable as err:
        print(f"graph: not available, names are not marked ({err})", flush=True)
    print(f"Local SQLite Bible API v2 running at http://127.0.0.1:{PORT}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        con.close()


if __name__ == "__main__":
    main()
