#!/usr/bin/env python3
"""Download and convert written sermons/devotions from utmost.org, havannacsoport.hu, ccel.org, and zimanyi.hu."""

from __future__ import annotations

import html
import json
import re
import subprocess
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SermonCorpusDownloader/1.0)"}
BASE_DIR = Path(__file__).parent


def fetch_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def html_to_text(raw_html: str | None) -> str:
    if not raw_html:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.IGNORECASE)
    text = re.sub(r"</(p|div|h[1-6]|li|blockquote|tr)>", "\n\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def download_oswald_chambers() -> None:
    out_dir = BASE_DIR / "utmost_org"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "oswald_chambers_utmost.json"

    items = []
    page = 1
    while True:
        url = f"https://utmost.org/wp-json/wp/v2/classic?per_page=100&page={page}"
        try:
            data = json.loads(fetch_bytes(url).decode("utf-8"))
        except Exception:
            break
        if not data:
            break
        for row in data:
            title = html_to_text((row.get("title") or {}).get("rendered"))
            body_html = (row.get("content") or {}).get("rendered") or ""
            body_text = html_to_text(body_html)
            acf = row.get("acf") or {}
            items.append({
                "id": f"utmost_{row.get('id')}",
                "source": "utmost.org",
                "source_url": row.get("link"),
                "author": "Oswald Chambers",
                "title": title,
                "date": row.get("date"),
                "language": "en",
                "book": "My Utmost for His Highest (Classic)",
                "scripture": acf.get("scripture") if isinstance(acf, dict) else None,
                "text": body_text,
                "html": body_html,
            })
        page += 1

    out_file.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] Oswald Chambers: {len(items)} entries -> {out_file}", flush=True)


def download_carl_eichhorn() -> None:
    out_dir = BASE_DIR / "havannacsoport_hu"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "carl_eichhorn_isten_muhelyeben.json"

    url = "https://www.havannacsoport.hu/index.php/isten-muhelyeben-carl-eichorn"
    raw_html = fetch_bytes(url).decode("utf-8", errors="replace")
    m = re.search(r'<div class="com-content-article__body">(.*?)</div>\s*(?:<ul|<nav|<footer|<section|$)', raw_html, re.S)
    body_html = m.group(1) if m else raw_html
    plain = html_to_text(body_html)

    month_re = (
        r"(Január|Február|Március|Április|Május|Június|Július|Augusztus|"
        r"Szeptember|Október|November|December)\s+\d{1,2}\.?"
    )
    pattern = re.compile(rf"(?mi)^[ \t]*({month_re})(?:\s|$)")
    matches = list(pattern.finditer(plain))

    entries = []
    for i, match in enumerate(matches):
        start = match.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(plain)
        chunk = plain[start:end].strip()
        lines = [ln.strip() for ln in chunk.splitlines() if ln.strip()]
        day_label = lines[0] if lines else ""
        title = lines[1] if len(lines) > 1 else day_label
        entries.append({
            "id": f"eichhorn_{i+1:03d}",
            "source": "havannacsoport.hu",
            "source_url": url,
            "author": "Carl Eichhorn",
            "book": "Isten műhelyében",
            "day": day_label,
            "title": title,
            "language": "hu",
            "text": chunk,
        })

    out_file.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] Carl Eichhorn: {len(entries)} entries -> {out_file}", flush=True)


def download_john_wesley() -> None:
    out_dir = BASE_DIR / "ccel_org"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "john_wesley_sermons.json"

    url = "https://ccel.org/ccel/w/wesley/sermons/cache/sermons.txt"
    txt = fetch_bytes(url).decode("utf-8", errors="replace")
    # Find actual sermon sections (skip table of contents by starting after line 900)
    lines = txt.splitlines()
    body_start = 0
    for idx, line in enumerate(lines):
        if line.strip() == "First Series":
            body_start = idx
            break
    body_txt = "\n".join(lines[body_start:])

    pattern = re.compile(r"(?m)^(Sermon \d+(?:\s*\[\d+\])?)\s*$")
    matches = list(pattern.finditer(body_txt))

    sermons = []
    for i, match in enumerate(matches):
        start = match.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body_txt)
        chunk = body_txt[start:end].strip()
        # Strip CCEL footer if last sermon
        chunk = re.split(r"\n\s*_{10,}\s*\n\s*Indexes", chunk)[0].strip()
        chunk_lines = [ln.strip() for ln in chunk.splitlines() if ln.strip()]
        sermon_num = chunk_lines[0] if chunk_lines else f"Sermon {i+1}"
        title = chunk_lines[1] if len(chunk_lines) > 1 else sermon_num
        title = re.sub(r"\s*\[\d+\]\s*$", "", title).strip()
        sermons.append({
            "id": f"wesley_{i+1:03d}",
            "source": "ccel.org",
            "source_url": "https://ccel.org/ccel/w/wesley/sermons",
            "author": "John Wesley",
            "collection": "Sermons on Several Occasions",
            "sermon_number": sermon_num,
            "title": title,
            "language": "en",
            "text": chunk,
        })

    out_file.write_text(json.dumps(sermons, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] John Wesley: {len(sermons)} sermons -> {out_file}", flush=True)


def download_zimanyi_hu() -> None:
    out_dir = BASE_DIR / "zimanyi_hu"
    raw_dir = out_dir / "raw_files"
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "zimanyi_hu_writings.json"

    page_url = "https://zimanyi.hu/?page_id=154"
    page_html = fetch_bytes(page_url).decode("utf-8", errors="replace")
    links = sorted(set(re.findall(r'https?://(?:www\.)?zimanyi\.hu/download/[^"\' <>]+', page_html)))

    items = []
    for idx, link in enumerate(links, 1):
        parsed = urllib.parse.urlparse(link)
        fname = Path(urllib.parse.unquote(parsed.path)).name
        if not fname or "." not in fname:
            continue
        ext = Path(fname).suffix.lower()
        if ext not in {".rtf", ".doc", ".docx", ".txt", ".pdf"}:
            continue
        local_path = raw_dir / fname
        try:
            if not local_path.exists():
                encoded_url = urllib.parse.quote(link, safe=":/?&=%")
                local_path.write_bytes(fetch_bytes(encoded_url))
            text = ""
            if ext in {".rtf", ".doc", ".docx"}:
                res = subprocess.run(
                    ["textutil", "-convert", "txt", "-stdout", str(local_path)],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                text = res.stdout.strip()
            elif ext == ".txt":
                text = local_path.read_text(encoding="utf-8", errors="replace").strip()

            if text:
                title = Path(fname).stem.replace("_", " ").strip()
                items.append({
                    "id": f"zimanyi_hu_{idx:03d}",
                    "source": "zimanyi.hu",
                    "source_url": link,
                    "author": "Zimányi József id. (gyűjtemény / zimanyi.hu)",
                    "title": title,
                    "filename": fname,
                    "language": "hu",
                    "text": text,
                })
        except Exception as e:
            print(f"[warn] zimanyi.hu skip {fname}: {e}", flush=True)

    out_file.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] zimanyi.hu: {len(items)} documents -> {out_file}", flush=True)


def main():
    download_oswald_chambers()
    download_carl_eichhorn()
    download_john_wesley()
    download_zimanyi_hu()


if __name__ == "__main__":
    main()
