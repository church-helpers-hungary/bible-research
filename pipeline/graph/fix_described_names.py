#!/usr/bin/env python3
"""People the Bible mentions but does not name (2026-11-18): "father of Elizabeth", "a wife of Lot",
"daughter of Annas". TIPNR gives them ids like father_of_Elizabeth@Luk.1.5. Three fixes, no model:

1. Hungarian name. hungarian_names.py took the word aligned in the verse, which is the OTHER person's
   name: "father of Elizabeth" was "Erzsébet", "a wife of Peter" "Péter", "daughter of Annas" "Kajafás".
   Now "<that person's Hungarian name> <role>": "Erzsébet apja", "Péter felesége", "Annás lánya".
   The person is the linked entity with that English name, else the most mentioned one of that name.
   Names filled earlier by fill_missing_names.py ("a fáraó leánya", "Éli felesége") stay.
2. Uncertain links. TIPNR's description marks some relatives with "(?)" ("father of Elizabeth and the
   wife of Heli (?)") while its relative columns do not, so the link looked certain. A link to a
   person whose name is followed by "(?)" in the description is set uncertain.
3. A brief copied from the other person ("father of Elizabeth": "The wife of Zechariah and mother of
   John the Baptist") is replaced by "<Role> of <name>; not named in the Bible." with its Hungarian
   text, which goes to D1 hu_en (--d1 databases; --sql writes the statements for the online D1).

Updates pipeline/graph/out/graph.sqlite and Neo4j (names, briefs, uncertain flags). Run after
fill_missing_names.py / fix_compound_names.py.

Usage:  python3 pipeline/graph/fix_described_names.py [--dry] [--d1 DB ...] [--sql FILE]
"""
import argparse
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
ROLE = {  # TIPNR id prefix -> (Hungarian possessive, English)
    "father": ("apja", "Father"), "mother": ("anyja", "Mother"), "wife": ("felesége", "Wife"),
    "a_wife": ("felesége", "A wife"), "husband": ("férje", "Husband"), "son": ("fia", "Son"),
    "daughter": ("lánya", "Daughter"), "daughter1": ("idősebb lánya", "Elder daughter"),
    "daughter2": ("fiatalabb lánya", "Younger daughter"), "sister": ("testvére", "Sister"),
    "motherInLaw": ("anyósa", "Mother-in-law"),
}
OVERRIDES = [  # (id, Hungarian name, why)
    ("Salome@Mat.14.6=G2266H", "Heródiás lánya",
     "Mt 14,6 calls her only 'Heródiás lánya'; the name Salome comes from Josephus (Ant. 18.5.4)"),
    ("Lo-ruhamah@Hos.1.6-=H3819", "Nincs irgalom", "Hos 1,6 RÚF translates the name: 'Nincs irgalom'"),
]
ID = re.compile(r"^(" + "|".join(sorted(ROLE, key=len, reverse=True)) + r")_of_([A-Z][A-Za-z]+)@")
UNSURE = re.compile(r'<strong="([GH]\d+[A-Za-z]?)">[^<]*</strong>[^<;]{0,40}?\(\?\)')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--d1", nargs="*", default=[])
    ap.add_argument("--sql")
    a = ap.parse_args()
    g = sqlite3.connect(HERE / "out" / "graph.sqlite")
    ent = {i: (en, hu, b) for i, en, hu, b in g.execute("SELECT id, name_en, name_hu, brief FROM entities")}
    how = {i: h for i, h in g.execute("SELECT entity_id, how FROM entity_names_hu")}
    links = g.execute("SELECT from_id, rel, to_id, uncertain FROM entity_links").fetchall()
    near = {}
    for f, r, t, _ in links:
        near.setdefault(f, set()).add(t)
        near.setdefault(t, set()).add(f)
    by_en = {}
    for i, (en, hu, _) in ent.items():
        if hu:
            by_en.setdefault(en, []).append(i)
    vc = {i: v or 0 for i, v in g.execute("SELECT id, verse_count FROM entities")}

    names, briefs = [], []
    for i, (en, hu, brief) in ent.items():
        m = ID.match(i)
        if not m:
            continue
        role, who = m.group(1), m.group(2)
        cands = [x for x in near.get(i, ()) if ent[x][0] == who and ent[x][1]] or \
                sorted(by_en.get(who, []), key=lambda x: -vc[x])
        if not cands:
            continue
        who_hu = ent[cands[0]][1]
        new = f"{who_hu} {ROLE[role][0]}"
        if (how.get(i) or "").startswith("fill_") or hu == new:
            pass
        else:
            names.append((i, en, hu, new))
        # a brief that is the other person's brief word for word
        if brief and any(ent[x][2] == brief for x in near.get(i, ())):
            b_en = f"{ROLE[role][1]} of {who}; not named in the Bible."
            b_hu = f"{who_hu} {ROLE[role][0]}; a Biblia nem nevezi meg."
            briefs.append((i, brief, b_en, b_hu))

    # "Ben-X" (son of X): the Hungarian Bibles translate it, "Húr fia" (1Kgs 4:8-13); the stored name
    # was the father's ("Húr")
    for i, (en, hu, _) in ent.items():
        m = re.match(r"Ben-([A-Za-z]+)$", en or "")
        if not m or i.startswith("Ben-hadad") or i.startswith("Ben-ammi") or i.startswith("Ben-oni"):
            continue
        fathers = [ent[t][1] for f, r, t, _ in links if f == i and r == "child_of" and ent[t][1]]
        if fathers and hu == fathers[0]:
            names.append((i, en, hu, f"{fathers[0]} fia"))
    # named in the Bible only by a description or a translated name; the stored name was a parent's
    for i, new, why in OVERRIDES:
        if i in ent and ent[i][1] != new:
            names.append((i, ent[i][0], ent[i][1], new))
            print(f"  ({why})")

    # "(?)" after a relative's name in the TIPNR description: that link is uncertain
    unsure = []
    by_suffix = {i.split("=")[-1]: i for i in ent if "=" in i}
    for line in (HERE / "src/tipnr/TIPNR.txt").read_text(encoding="utf-8", errors="replace").splitlines():
        cols = line.split("\t")
        if len(cols) < 8 or "@" not in cols[0] or cols[0] not in ent:
            continue
        for s in UNSURE.findall(line):
            other = by_suffix.get(s)
            if not other:
                continue
            for f, r, t, u in links:
                if not u and {f, t} == {cols[0], other} and r in ("child_of", "partner_of", "sibling_of"):
                    unsure.append((f, r, t))

    unsure = list(dict.fromkeys(unsure))
    for i, en, hu, new in names:
        print(f"  name   {en:28} {hu:14} -> {new}")
    for i, old, b_en, b_hu in briefs:
        print(f"  brief  {i[:34]:34} {old[:40]!r} -> {b_hu}")
    for f, r, t in unsure:
        print(f"  unsure {f[:34]:34} {r} {t[:34]}")
    print(f"{len(names)} names, {len(briefs)} briefs, {len(unsure)} links made uncertain")
    if a.dry:
        return

    g.executemany("UPDATE entities SET name_hu = ? WHERE id = ?", [(n[3], n[0]) for n in names])
    g.executemany("UPDATE entity_names_hu SET name_hu = ?, how = 'described' WHERE entity_id = ?", [(n[3], n[0]) for n in names])
    g.executemany("UPDATE entities SET brief = ? WHERE id = ?", [(b[2], b[0]) for b in briefs])
    g.executemany("UPDATE entity_links SET uncertain = 1 WHERE from_id = ? AND rel = ? AND to_id = ?", unsure)
    g.commit()

    sys.path.insert(0, str(ROOT / "scripts"))
    import local_api  # noqa: E402  (graph_query with pipeline/graph/.env; the Neo4j HTTP API)
    if names:
        local_api.graph_query("UNWIND $rows AS r MATCH (e:Entity {id: r.id}) SET e.name_hu = r.name",
                              rows=[{"id": n[0], "name": n[3]} for n in names])
    if briefs:
        local_api.graph_query("UNWIND $rows AS r MATCH (e:Entity {id: r.id}) SET e.brief = r.brief",
                              rows=[{"id": b[0], "brief": b[2]} for b in briefs])
    for f, r, t in unsure:
        local_api.graph_query(f"MATCH (a:Entity {{id: $f}})-[x:{r.upper()}]-(b:Entity {{id: $t}}) SET x.uncertain = true", f=f, t=t)
    hu_rows = [(b[2], b[3]) for b in briefs]
    for db in a.d1:
        c = sqlite3.connect(db)
        c.executemany("INSERT OR REPLACE INTO hu_en (en, hu) VALUES (?, ?)", hu_rows)
        c.commit()
    if a.sql:
        q = lambda s: "'" + s.replace("'", "''") + "'"
        Path(a.sql).write_text("".join(f"INSERT OR REPLACE INTO hu_en (en, hu) VALUES ({q(e)}, {q(h)});\n" for e, h in hu_rows))
    print("written: graph.sqlite, Neo4j" + (", " + ", ".join(a.d1) if a.d1 else "") + (f", {a.sql}" if a.sql else ""))


if __name__ == "__main__":
    main()
