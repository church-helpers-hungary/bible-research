#!/usr/bin/env python3
"""Dictionary form of the Hungarian names in the graph, checked by GPT-6.1 Sol.

pipeline/graph/hungarian_names.py derives each name from the word forms in the Hungarian Bible text by rule;
some stay inflected ("Filippibe", "Antiókhiába", "Kúsan-Risátaimot", "Kénáné"). Here the model sees
the English name, the current Hungarian name and the attested forms, and answers with the
uninflected name as the RÚF / revised Károli Bible writes it. An answer is accepted only if it begins
like an attested form (same first three letters, accents ignored) and is not longer than the longest
one - so the model can strip an ending, not invent a name.

Writes table name_fixes(name_en, old, new, forms) and updates entities.name_hu and
entity_names_hu in pipeline/graph/out/graph.sqlite. Run after pipeline/graph/hungarian_names.py. Sends only names.

Usage:  python3 pipeline/translate-api/fix_names.py [--dry]
"""
import json
import re
import sqlite3
import sys
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import oai  # noqa: E402

SYSTEM = (
    "You get biblical proper names. For each: the English name, the current Hungarian name (derived by rule, "
    "possibly still carrying a case ending or possessive suffix), and inflected forms seen in the Hungarian Bible. "
    "Answer with the Hungarian dictionary form (nominative, no case ending) as written in the Hungarian Protestant "
    "Bible (RÚF 2014 / revised Károli). If the current name is already the dictionary form, repeat it unchanged. "
    "Never translate or modernise a name; only remove endings and fix the final vowel length "
    "(Antiókhiába -> Antiókhia, Filippibe -> Filippi, Kénáné -> Kénán, Corá -> Córá only if the Bible writes it so). "
    "Input: JSON list of {n, en, hu, forms}. Output: only a JSON list of {n, hu}."
)


def fold(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def main():
    g = sqlite3.connect(HERE.parent / "graph/out/graph.sqlite")
    rows = g.execute("SELECT e.id, e.name_en, n.name_hu, n.forms FROM entity_names_hu n JOIN entities e ON e.id = n.entity_id "
                     "WHERE n.name_hu IS NOT NULL AND n.name_hu <> ''").fetchall()
    groups = {}
    for eid, en, hu, forms in rows:
        groups.setdefault((en, hu, forms or ""), []).append(eid)
    todo = [{"n": i, "en": en, "hu": hu, "forms": list(json.loads(forms)) if forms else []}
            for i, (en, hu, forms) in enumerate(groups)]
    keys = list(groups)
    print(f"{len(rows)} names, {len(todo)} distinct to check")

    def ask(batch):
        text, cost = oai.chat(SYSTEM, json.dumps(batch, ensure_ascii=False))
        m = re.search(r"\[.*\]", text, flags=re.S)
        try:
            return {int(x["n"]): str(x["hu"]).strip() for x in json.loads(m.group(0))}, cost
        except Exception:
            return {}, cost

    cache_path = HERE / "output" / "name_answers.json"       # answers by (en, hu, forms): a rerun is free
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    ckey = lambda t: json.dumps([t["en"], t["hu"], t["forms"]], ensure_ascii=False)
    missing = [t for t in todo if ckey(t) not in cache]
    batches = [missing[i:i + 40] for i in range(0, len(missing), 40)]
    by_n = {t["n"]: t for t in todo}
    cost = 0.0
    with ThreadPoolExecutor(4) as ex:
        for got, c in ex.map(ask, batches):
            cost += c
            for n, hu in got.items():
                if n in by_n:
                    cache[ckey(by_n[n])] = hu
    cache_path.parent.mkdir(exist_ok=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=0))
    answers = {t["n"]: cache[ckey(t)] for t in todo if ckey(t) in cache}
    fixes, rejected = [], []
    for t in todo:
        new = answers.get(t["n"])
        if not new or new == t["hu"]:
            continue
        known = t["forms"] + [t["hu"]]
        k = min(3, len(new))
        ok = any(fold(new)[:k] == fold(f)[:k] for f in known) and len(new) <= max(len(f) for f in known) and " " not in new.strip() or \
            fold(new) == fold(t["hu"])
        (fixes if ok else rejected).append((t["en"], t["hu"], new, json.dumps(t["forms"], ensure_ascii=False), t["n"]))
    print(f"answers {len(answers)} of {len(todo)}; changed {len(fixes)}, rejected {len(rejected)}; cost ${cost:.2f}")
    for en, old, new, _, _ in fixes[:60]:
        print(f"  {en:<22} {old} -> {new}")
    if rejected:
        print("rejected:", [(r[0], r[1], r[2]) for r in rejected[:25]])
    if "--dry" in sys.argv:
        return
    g.execute("DROP TABLE IF EXISTS name_fixes")
    g.execute("CREATE TABLE name_fixes (name_en TEXT, old TEXT, new TEXT, forms TEXT)")
    g.executemany("INSERT INTO name_fixes VALUES (?,?,?,?)", [f[:4] for f in fixes])
    for en, old, new, _, n in fixes:
        for eid in groups[keys[n]]:
            g.execute("UPDATE entities SET name_hu = ? WHERE id = ?", (new, eid))
            g.execute("UPDATE entity_names_hu SET name_hu = ?, how = ? WHERE entity_id = ?",
                      (new, f"model-normalised ({oai.MODEL}) from: {old}", eid))
    g.commit()


if __name__ == "__main__":
    main()
