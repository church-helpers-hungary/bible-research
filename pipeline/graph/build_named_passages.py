#!/usr/bin/env python3
"""Check the curated named-passage list and write the files the vectorizer will use (step V0).

Reads pipeline/graph/named_passages.txt, checks every range against the Bible text in
pipeline/v2db/out/bible_v2_plan.sqlite, and writes:
  pipeline/graph/out/named_passages.json        - {id, names_hu, names_en, ranges:[{start,end,verses}]}
  pipeline/graph/named_passages_review.md       - the sheet for the human review: each range with the
                                         first and last verse (RK2011) and any warning.

Checks per range: both ends exist in RK2011 and BSB; start <= end; and whether the start / end
fall on a section-heading boundary in any of RK2011, RUF, EFO, BSB (a range that cuts through
every translation's sections is flagged, not rejected). No model, no network.

Usage:  python3 pipeline/graph/build_named_passages.py
"""
import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE.parent / "v2db/out/bible_v2_plan.sqlite"
SRC = HERE / "named_passages.txt"
HEADING_TRANSLATIONS = ("rk2011", "ruf", "efo", "bsb")


def main():
    db = sqlite3.connect(DB)
    books = {r[0]: (r[1], r[2]) for r in db.execute("SELECT osis, ord, name_hu FROM books")}
    order, text = {}, {}
    rows = db.execute("SELECT osis_id, book, chapter, verse, text_plain FROM verses "
                      "WHERE translation_id='rk2011'").fetchall()
    rows.sort(key=lambda r: (books[r[1]][0], r[2], r[3]))
    last_verse = {}
    for i, (osis, book, ch, v, t) in enumerate(rows):
        order[osis], text[osis] = i, t or ""
        last_verse[(book, ch)] = max(last_verse.get((book, ch), 0), v)
    bsb = {r[0] for r in db.execute("SELECT osis_id FROM verses WHERE translation_id='bsb'")}
    starts, ends = set(), set()
    for tr in HEADING_TRANSLATIONS:
        for s, e in db.execute("SELECT osis_start, osis_end FROM headings WHERE translation_id=?", (tr,)):
            starts.add(s), ends.add(e)

    def parse_range(spec):
        m = re.fullmatch(r"(\w+)\.(\d+)(?:\.(\d+))?(?:-(\d+)(?:\.(\d+))?)?", spec)
        if not m or m.group(1) not in books:
            raise ValueError(f"cannot read range '{spec}'")
        book, a, b, c, d = m.group(1), *(int(x) if x else None for x in m.groups()[1:])
        if b is None:                       # Matt.5 or Matt.5-7: whole chapters
            if d is not None:
                raise ValueError(f"mixed range '{spec}'")
            c1, v1, c2 = a, 1, c or a
            v2 = last_verse.get((book, c2))
        elif c is None:                     # Matt.7.12
            c1, v1, c2, v2 = a, b, a, b
        elif d is None:                     # not allowed: Matt.5.3-12 is ambiguous
            raise ValueError(f"write the end as chapter.verse in '{spec}'")
        else:                               # Matt.5.3-5.12
            c1, v1, c2, v2 = a, b, c, d
        return f"{book}.{c1}.{v1}", f"{book}.{c2}.{v2}"

    def ref_hu(s, e):
        b, c1, v1 = s.split(".")
        _, c2, v2 = e.split(".")
        name = books[b][1]
        if s == e:
            return f"{name} {c1}:{v1}"
        return f"{name} {c1}:{v1}–{v2}" if c1 == c2 else f"{name} {c1}:{v1}–{c2}:{v2}"

    def snip(t, n=70):
        t = " ".join(t.split())
        return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " …"

    items, problems, seen_ids, seen_names = [], [], set(), {}
    section, sections = "", []
    for ln, line in enumerate(SRC.read_text().splitlines(), 1):
        line = line.strip()
        m = re.match(r"# --- (.+) ---", line)
        if m:
            section = m.group(1)
            continue
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 4:
            problems.append(f"line {ln}: expected 4 fields")
            continue
        pid, hu, en, rng = parts
        if pid in seen_ids:
            problems.append(f"line {ln}: duplicate id {pid}")
        seen_ids.add(pid)
        names_hu = [n.strip() for n in hu.split(";") if n.strip()]
        names_en = [n.strip() for n in en.split(";") if n.strip()]
        for n in names_hu + names_en:
            if n.lower() in seen_names:
                problems.append(f"line {ln}: name '{n}' also used by {seen_names[n.lower()]}")
            seen_names[n.lower()] = pid
        ranges = []
        for spec in (r.strip() for r in rng.split(";")):
            try:
                s, e = parse_range(spec)
            except ValueError as err:
                problems.append(f"line {ln} ({pid}): {err}")
                continue
            warn = []
            for end in (s, e):
                if end not in order:
                    problems.append(f"line {ln} ({pid}): {end} is not a verse in RK2011")
                elif end not in bsb:
                    warn.append(f"{end} missing in BSB")
            if s not in order or e not in order:
                continue
            if order[s] > order[e]:
                problems.append(f"line {ln} ({pid}): {spec} ends before it starts")
                continue
            n = order[e] - order[s] + 1
            if n > 1:
                if s not in starts:
                    warn.append("start is inside a section in every translation")
                if e not in ends:
                    warn.append("end is inside a section in every translation")
            ranges.append({"start": s, "end": e, "verses": n, "warn": warn})
        items.append({"id": pid, "section": section, "names_hu": names_hu, "names_en": names_en, "ranges": ranges})
        if section not in sections:
            sections.append(section)

    if problems:
        print("\n".join(problems))
        sys.exit(f"{len(problems)} problem(s) - nothing written")

    out = [{"id": it["id"], "names_hu": it["names_hu"], "names_en": it["names_en"],
            "ranges": [{k: r[k] for k in ("start", "end", "verses")} for r in it["ranges"]]} for it in items]
    (HERE / "out").mkdir(exist_ok=True)
    (HERE / "out" / "named_passages.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))

    n_ranges = sum(len(it["ranges"]) for it in items)
    flagged = [(it, r) for it in items for r in it["ranges"] if r["warn"]]
    md = ["# Named passages — review sheet", "",
          f"{len(items)} named passages, {n_ranges} ranges, "
          f"{sum(len(it['names_hu']) + len(it['names_en']) for it in items)} names. "
          f"Every range exists in the text; {len(flagged)} ranges start or end inside a section "
          "(marked ⚠ — look at these first).", "",
          "How to review: edit `pipeline/graph/named_passages.txt` (one line per passage), then run "
          "`python3 pipeline/graph/build_named_passages.py`. Check that (1) the Hungarian names are the ones "
          "people would type, (2) the first and last verse shown are where the passage begins and ends.", ""]
    for sec in sections:
        md += [f"## {sec}", "", "| Names | Range | First verse | Last verse | |", "|---|---|---|---|---|"]
        for it in (i for i in items if i["section"] == sec):
            names = "**" + it["names_hu"][0] + "**" + "".join(f"<br>{n}" for n in it["names_hu"][1:]) \
                    + "".join(f"<br>*{n}*" for n in it["names_en"])
            for k, r in enumerate(it["ranges"]):
                last = snip(text[r["end"]]) if r["verses"] > 1 else ""
                md.append(f"| {names if k == 0 else ''} | {ref_hu(r['start'], r['end'])} ({r['verses']}) | "
                          f"{snip(text[r['start']])} | {last} | {'⚠ ' + '; '.join(r['warn']) if r['warn'] else ''} |")
        md.append("")
    (HERE / "named_passages_review.md").write_text("\n".join(md))
    print(f"{len(items)} passages, {n_ranges} ranges, {len(flagged)} flagged")
    for it, r in flagged:
        print(f"  ⚠ {it['id']:<24} {r['start']}-{r['end']}: {'; '.join(r['warn'])}")


if __name__ == "__main__":
    main()
