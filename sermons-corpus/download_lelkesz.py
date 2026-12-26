#!/usr/bin/env python3
"""Download written sermons from api.lelkesz.com into clean JSON files."""

from __future__ import annotations

import concurrent.futures
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE_API = "https://api.lelkesz.com"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SermonCorpusDownloader/1.0)"}

PREACHERS = [
    (12, "cseri_kalman", "Cseri Kálmán"),
    (11303266, "vegh_tamas", "Végh Tamás"),
    (11, "joo_sandor_dr", "Joó Sándor Dr."),
    (11303262, "zimanyi_jozsef_id", "Zimányi József id."),
    (11303276, "spurgeon_charles", "Spurgeon, Charles"),
]


def fetch_json(url: str, retries: int = 4) -> dict:
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            if attempt == retries - 1:
                raise
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed to fetch {url}")


def html_to_text(raw_html: str | None) -> str:
    if not raw_html:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.IGNORECASE)
    text = re.sub(r"</(p|div|h[1-6]|li|blockquote|tr)>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_field_value(field) -> str:
    if isinstance(field, dict):
        return html_to_text(field.get("value"))
    if isinstance(field, str):
        return html_to_text(field)
    return ""


def normalize_node(node: dict, default_author: str) -> dict:
    body_obj = node.get("body") or {}
    body_html = body_obj.get("value") if isinstance(body_obj, dict) else (body_obj if isinstance(body_obj, str) else "")
    body_text = html_to_text(body_html)

    transcript = extract_field_value(node.get("field_machine_transcript"))
    if not body_text and transcript:
        body_text = transcript

    refs = []
    for ref in node.get("field_main_verb_reference") or []:
        if isinstance(ref, dict) and ref.get("label"):
            refs.append(ref["label"])

    preacher = node.get("field_preacher") or {}
    author = preacher.get("label") or default_author
    denom = (node.get("denomination") or {}).get("label") or (preacher.get("field_denomination") or {}).get("label")
    series = (node.get("field_series") or {}).get("label") if isinstance(node.get("field_series"), dict) else None
    cong = (node.get("field_congregation") or {}).get("label") if isinstance(node.get("field_congregation"), dict) else None

    nid = node.get("nid") or node.get("id")
    url_path = node.get("url") or f"/predikacio/{nid}"

    return {
        "id": f"lelkesz_{nid}",
        "nid": nid,
        "source": "lelkesz.com",
        "source_url": f"https://lelkesz.com{url_path}",
        "author": author,
        "title": (node.get("title") or "").strip(),
        "date": node.get("field_date"),
        "language": node.get("langcode") or "hu",
        "denomination": denom,
        "bible_references": refs,
        "series": series,
        "congregation": cong,
        "text": body_text,
        "beginning_prayer": extract_field_value(node.get("field_beginning_prayer")) or None,
        "benediction": extract_field_value(node.get("field_benediction")) or None,
        "main_verse_text": extract_field_value(node.get("field_main_verb_text")) or None,
        "html": body_html or None,
    }


def list_all_nids(tid: int) -> list[int]:
    nids = []
    page = 0
    while True:
        url = f"{BASE_API}/api/v2/list?media=text&preacher={tid}&page={page}"
        res = fetch_json(url)
        items = res.get("data") or []
        for item in items:
            nid = item.get("nid") or item.get("id")
            if nid:
                nids.append(nid)
        paging = res.get("paging") or {}
        page_count = paging.get("page_count", 1)
        page += 1
        if page >= page_count or not items:
            break
    return nids


def download_preacher(tid: int, slug: str, name: str, out_dir: Path) -> None:
    out_file = out_dir / f"{slug}.json"
    if out_file.exists():
        print(f"[skip] {name}: {out_file} already exists", flush=True)
        return

    nids = list_all_nids(tid)
    print(f"[list] {name} ({tid}): {len(nids)} text sermons", flush=True)
    if not nids:
        return

    results = [None] * len(nids)
    errors = 0

    def fetch_one(idx_nid):
        idx, nid = idx_nid
        node = fetch_json(f"{BASE_API}/api/v2/node/{nid}")
        return idx, normalize_node(node, name)

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for idx, item in pool.map(fetch_one, enumerate(nids)):
            results[idx] = item

    clean_results = [r for r in results if r is not None and r.get("text")]
    out_file.write_text(json.dumps(clean_results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] {name}: saved {len(clean_results)} sermons -> {out_file}", flush=True)


def main():
    out_dir = Path(__file__).parent / "lelkesz_com"
    out_dir.mkdir(parents=True, exist_ok=True)
    targets = sys.argv[1:] if len(sys.argv) > 1 else None
    for tid, slug, name in PREACHERS:
        if targets and slug not in targets:
            continue
        download_preacher(tid, slug, name, out_dir)


if __name__ == "__main__":
    main()
