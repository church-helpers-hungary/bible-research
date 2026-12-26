#!/usr/bin/env python3
"""Split the sermon corpus into ~1,500-character chunks (text only - no model, safe on this Mac).

Reads pipeline/sermons-corpus/*/*.json (list of {id, author, title, text, ...}); writes
  pipeline/sermons-corpus/out/chunks.jsonl.gz   one record per chunk (payload + the text that gets embedded)
  pipeline/sermons-corpus/out/embed_in.jsonl.gz only {i, t}: what the GPU job needs (smaller upload)

Rules
  - paragraphs (blank lines) are kept together; text with no paragraphs (hard-wrapped Wesley,
    one-block lelkesz.com sermons) is split on sentence ends; a sentence over MAX is cut on spaces
  - target 1500 chars, hard max 1800, the last sentence(s) (<= 300 chars) repeat at the start of the
    next chunk, so a thought on a boundary is whole in one of the two
  - chunks under 200 chars are dropped (short notes, "[Béthel ifi tábor]" placeholders)
  - the embedded text is "<title> - <author>\\n<chunk>" so a chunk knows what sermon it is from
  - "[gépi fordítás]" (machine translation, Spurgeon) is removed from the text and kept as a flag
  - parallel: one worker process per sermon batch (multiprocessing.Pool)

Usage:  python3 -I pipeline/sermons-corpus/chunk_sermons.py [--stats]
"""
import gzip
import json
import re
import sys
from multiprocessing import Pool
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
TARGET, MAX, OVERLAP, MIN = 1500, 1800, 300, 200
MT_MARK = re.compile(r"\[gépi fordítás\]\s*", re.I)
SENT = re.compile(r"(?<=[.!?…»”\"])\s+(?=[A-ZÁÉÍÓÖŐÚÜŰ„“\"(\[«])")


def units(text: str) -> list[str]:
    out = []
    for para in re.split(r"\n\s*\n", text):
        para = re.sub(r"\s+", " ", para).strip()
        if not para:
            continue
        if len(para) <= TARGET:
            out.append(para)
            continue
        for s in SENT.split(para):
            while len(s) > MAX:                       # no sentence end: cut on a space
                cut = s.rfind(" ", 0, TARGET)
                cut = cut if cut > 200 else TARGET
                out.append(s[:cut].strip())
                s = s[cut:].strip()
            if s:
                out.append(s)
    return out


def chunk_text(text: str) -> list[str]:
    chunks, cur, size = [], [], 0
    for u in units(text):
        if cur and size + len(u) + 1 > TARGET:
            chunks.append(" ".join(cur))
            tail = cur[-1] if len(cur[-1]) <= OVERLAP else ""
            cur, size = ([tail] if tail else []), len(tail)
        cur.append(u)
        size += len(u) + 1
    if cur:
        last = " ".join(cur)
        if chunks and len(last) < MIN:                 # a stub: glue it to the previous chunk
            chunks[-1] += " " + last
        else:
            chunks.append(last)
    return [c for c in chunks if len(c) >= MIN]


def do_sermon(args):
    src, s = args
    raw = s.get("text") or ""
    mt = bool(MT_MARK.search(raw))
    parts = chunk_text(MT_MARK.sub("", raw, count=1))
    refs = s.get("bible_references")
    if isinstance(refs, str):
        refs = [refs]
    base = {"sermon_id": s["id"], "author": s.get("author"), "title": s.get("title"),
            "date": s.get("date"), "url": s.get("source_url"), "lang": s.get("language"),
            "source": src, "series": s.get("series") or s.get("book") or s.get("collection"),
            "bible_references": refs or ([s["scripture"]] if s.get("scripture") else []),
            "machine_translated": mt}
    n = len(parts)
    return [{**base, "chunk": i, "chunks_in_sermon": n, "text": p,
             "embed": f"{s.get('title') or ''} - {s.get('author') or ''}\n{p}"} for i, p in enumerate(parts)]


def main():
    OUT.mkdir(exist_ok=True)
    jobs = []
    for f in sorted(HERE.glob("*/*.json")):
        for s in json.loads(f.read_text()):
            jobs.append((f.stem, s))
    print(f"{len(jobs):,} texts from {len({j[0] for j in jobs})} files", flush=True)
    with Pool() as pool:
        per = pool.map(do_sermon, jobs, chunksize=20)
    n = 0
    with gzip.open(OUT / "chunks.jsonl.gz", "wt") as a, gzip.open(OUT / "embed_in.jsonl.gz", "wt") as b:
        for recs in per:
            for r in recs:
                r["i"] = n
                a.write(json.dumps(r, ensure_ascii=False) + "\n")
                b.write(json.dumps({"i": n, "t": r["embed"]}, ensure_ascii=False) + "\n")
                n += 1
    lens = sorted(len(r["text"]) for recs in per for r in recs)
    print(f"{n:,} chunks; length min {lens[0]}, median {lens[len(lens)//2]}, p99 {lens[int(len(lens)*.99)]}, max {lens[-1]}")
    by = {}
    for recs in per:
        for r in recs:
            by[r["source"]] = by.get(r["source"], 0) + 1
    print(by)
    print("texts with no chunk:", sum(1 for recs in per if not recs))


if __name__ == "__main__":
    main()
