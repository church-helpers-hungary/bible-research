#!/usr/bin/env python3
"""Hungarian names for the entities that have none (2026-11-18): "Tribe of Judah", "Garmites",
"Unnamed#3", "wife of Heli", "Water Gate", ... showed in English on the Hungarian pages.

pipeline/graph/hungarian_names.py takes a name from the Hungarian Bible words aligned to the entity's verses;
groups with no verses, descriptions and a few rare names get nothing. Filled here, in this order:
  1. "Tribe of X": the Hungarian name of its founder X + " törzse" ("Júda törzse").
  2. a group / other named like a place that has a Hungarian name starting alike ("Egypt" -> "Egyiptom").
  3. "Unnamed#N": from the graph's family links ("Erzsébet apja"; "névtelen" when there is none).
  4. the rest: GPT-6.1 Sol (pipeline/translate-api/oai.py), given the English name, kind, English brief and
     up to two of its verses in RÚF 2014 / RK2011, answers with the name as that Bible writes it
     (or a short Hungarian description for described ones: "wife of Heli" -> "Éli felesége").
Answers are kept in table name_fills (pipeline/graph/out/graph.sqlite), so a rerun asks the model only for
new names. Updates entities.name_hu and entity_names_hu (how = fill_rule / fill_model). Run after
pipeline/graph/hungarian_names.py and pipeline/translate-api/fix_names.py, then pipeline/graph/sync_names_neo4j.py.
Sends only names, briefs and Bible verses.

Usage:  python3 pipeline/translate-api/fill_missing_names.py [--dry]
"""
import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import oai  # noqa: E402

GRAPH = ROOT / "graph/out/graph.sqlite"
BIBLE = ROOT / "v2db/out/bible_v2_plan.sqlite"
BATCH = 40

SYSTEM = (
    "You get biblical entities that have no Hungarian name yet: people, places, groups and other things from the "
    "Bible. For each: the English name, the kind, an English description, and up to two verses where it occurs "
    "in a Hungarian Protestant Bible (RÚF 2014 or revised Károli 2011). Answer with the Hungarian name as that "
    "Bible writes it: take the spelling from the given verses when the name occurs there (in dictionary form, "
    "nominative, without case endings). Without a verse, use the usual Hungarian Bible spelling. Rules: "
    "peoples and clans as the Hungarian Bible names them (lower-case adjective for gentilics, e.g. 'Garmites' -> "
    "'garmiak'); countries and peoples named like a land by the land ('Philistia' -> 'Filisztea'); "
    "descriptions get a short Hungarian description ('wife of Heli' -> 'Éli felesége', 'Jerusalem wives' -> "
    "'jeruzsálemi asszonyok', 'Queen of Sheba' -> 'Sába királynője'); gates, halls, festivals and psalm "
    "titles as the Hungarian Bible calls them ('Water Gate' -> 'Vízikapu'). Never invent a form the Bible "
    "contradicts. Input: JSON list of {n, en, kind, brief, verses}. Output: only a JSON list of {n, hu}."
)


def same_start(en, hu):
    """The place's name is the group's only if it starts alike ("Egypt" / "Egyiptom", not "Ammon" / "Rabbá")."""
    import unicodedata
    f = lambda x: "".join(c for c in unicodedata.normalize("NFD", x.lower()) if unicodedata.category(c) != "Mn")
    return f(en)[:2] == f(hu)[:2]


def main():
    dry = "--dry" in sys.argv
    g = sqlite3.connect(GRAPH)
    g.execute("CREATE TABLE IF NOT EXISTS name_fills (id TEXT PRIMARY KEY, name_en TEXT, name_hu TEXT, how TEXT)")
    missing = g.execute(
        "SELECT id, kind, name_en, coalesce(brief, ''), gender FROM entities "
        "WHERE kind <> 'event' AND (name_hu IS NULL OR name_hu = '')").fetchall()
    done = {i: (hu, how) for i, hu, how in g.execute("SELECT id, name_hu, how FROM name_fills")}
    hu_of = {i: hu for i, hu in g.execute("SELECT id, name_hu FROM entities WHERE name_hu <> ''")}
    place_hu = {}
    for en, hu, v in g.execute("SELECT name_en, name_hu, verse_count FROM entities WHERE kind = 'place' AND name_hu <> '' "
                                "ORDER BY verse_count"):
        place_hu[en] = hu                      # the most mentioned place of that name wins
    founders = {}
    for f, t in g.execute("SELECT from_id, to_id FROM entity_links WHERE rel = 'founded_by'"):
        founders.setdefault(f, t)
    children = {}
    parents = {}
    for c, p in g.execute("SELECT from_id, to_id FROM entity_links WHERE rel = 'child_of'"):
        children.setdefault(p, []).append(c)
        parents.setdefault(c, []).append(p)

    fills, ask = {}, []
    for i, kind, en, brief, gender in missing:
        if i in done:
            fills[i] = done[i]
            continue
        name = en.lstrip(">").strip()
        m = re.match(r"Tribe of (\w+)", name)
        if m and founders.get(i) in hu_of:
            fills[i] = (hu_of[founders[i]] + " törzse", "fill_rule")
        elif m:
            founder = g.execute("SELECT name_hu FROM entities WHERE kind = 'person' AND name_en = ? AND name_hu <> '' "
                                "ORDER BY verse_count DESC LIMIT 1", (m.group(1),)).fetchone()
            if founder:
                fills[i] = (founder[0] + " törzse", "fill_rule")
        elif kind in ("group", "other") and name in place_hu and same_start(name, place_hu[name]):
            fills[i] = (place_hu[name], "fill_rule")
        elif name.startswith("Unnamed"):
            kid = next((c for c in children.get(i, []) if c in hu_of), None)
            par = next((p for p in parents.get(i, []) if p in hu_of), None)
            if kid:
                role = {"Male": "apja", "Female": "anyja"}.get(gender, "szülője")
                fills[i] = (f"{hu_of[kid]} {role}", "fill_rule")
            elif par:
                role = {"Male": "fia", "Female": "lánya"}.get(gender, "gyermeke")
                fills[i] = (f"{hu_of[par]} {role}", "fill_rule")
            else:
                fills[i] = ("névtelen", "fill_rule")
        if i not in fills:
            ask.append((i, kind, name, brief))

    b = sqlite3.connect(BIBLE)
    items = []
    for n, (i, kind, name, brief) in enumerate(ask):
        verses = []
        for (osis,) in g.execute("SELECT DISTINCT osis_id FROM verse_entities WHERE entity_id = ? LIMIT 2", (i,)):
            row = b.execute("SELECT translation_id, text FROM verses WHERE osis_id = ? AND translation_id IN ('ruf', 'rk2011') "
                            "ORDER BY translation_id = 'ruf' DESC LIMIT 1", (osis,)).fetchone()
            if row:
                verses.append(f"{osis} ({row[0]}): {re.sub(r'<[^>]+>', '', row[1])}")
        items.append({"n": n, "en": name, "kind": kind, "brief": brief[:300], "verses": verses})
    print(f"{len(missing)} without a Hungarian name: {len(fills)} by rule or earlier answer, {len(items)} for the model")

    cost = 0.0
    for k in range(0, len(items), BATCH):
        part = items[k:k + BATCH]
        if dry:
            break
        text, c = oai.chat(SYSTEM, json.dumps(part, ensure_ascii=False))
        cost += c
        try:
            got = json.loads(re.sub(r"^```(json)?|```$", "", text.strip()).strip())
        except json.JSONDecodeError:
            print("unreadable answer:", text[:300])
            continue
        for a in got:
            n, hu = a.get("n"), (a.get("hu") or "").strip()
            if isinstance(n, int) and 0 <= n < len(ask) and hu and len(hu) <= 60:
                fills[ask[n][0]] = (hu, "fill_model")
    print(f"model cost: ${cost:.3f}")

    en_of = {i: en for i, _, en, _, _ in missing}
    for i, (hu, how) in sorted(fills.items()):
        print(f"  {how:10} {en_of[i][:40]:40} -> {hu}")
    if dry:
        return
    g.executemany("INSERT OR REPLACE INTO name_fills VALUES (?, ?, ?, ?)",
                  [(i, en_of[i], hu, how) for i, (hu, how) in fills.items()])
    g.executemany("UPDATE entities SET name_hu = ? WHERE id = ?", [(hu, i) for i, (hu, _) in fills.items()])
    g.executemany("INSERT INTO entity_names_hu (entity_id, name_hu, how) VALUES (?, ?, ?) "
                  "ON CONFLICT(entity_id) DO UPDATE SET name_hu = excluded.name_hu, how = excluded.how",
                  [(i, hu, how) for i, (hu, how) in fills.items()])
    g.commit()
    print(f"{len(fills)} names written to {GRAPH}")


if __name__ == "__main__":
    main()
