#!/usr/bin/env python3
"""Family links of the Herods that the Bible does not state, from Josephus (2026-11-18).

The Bible names the Herods but says little of how they are related: Heródiás and "Heródes király"
of Acts 12 (Agrippa I) were siblings, children of Aristobulus (a son of Herod the Great whom the
Bible never mentions); Agrippa II, Bernice and Drusilla were Agrippa I's children; Herodias'
daughter (Salome) married Philip the tetrarch. These come from Flavius Josephus, Antiquities of the
Jews 18.5.4 (18.130-142) and 19.9.1 (19.354), and Jewish War 2.11.6 (2.220).

Added to pipeline/graph/out/graph.sqlite and Neo4j with source = 'josephus', which the API reports as
`nonbiblical` and the web shows as "nem bibliai". One person is added: Aristobulus IV
(id Aristobulus_IV@josephus, no verses). The Hungarian brief goes to D1 hu_en (--d1, --sql).
Idempotent. Run after load_neo4j.py / the name fixes.

Usage:  python3 pipeline/graph/add_josephus_links.py [--dry] [--d1 DB ...] [--sql FILE]
"""
import argparse
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = "josephus"

HEROD = "Herod@Mat.2.1-Act=G2264G"
ARISTOBULUS = "Aristobulus_IV@josephus"
AGRIPPA1 = "Herod@Act.12.1-=G2264I"
AGRIPPA2 = "Agrippa@Act.25.13-=G0067"
HERODIAS = "Herodias@Mat.14.3-Luk=G2266G"
BERNICE = "Bernice@Act.25.13-=G0959"
DRUSILLA = "Drusilla@Act.24.24=G1409"
SALOME = "Salome@Mat.14.6=G2266H"
PHILIP_TETRARCH = "Philip@Luk.3.1=G5376I"

PERSON = {
    "id": ARISTOBULUS, "kind": "person", "name_en": "Aristobulus IV", "name_hu": "Arisztobulosz",
    "gender": "Male", "verse_count": 0, "source": SOURCE, "start_year": -31,
    "brief": "Son of Herod the Great and Mariamne; father of Herod Agrippa I and Herodias. Not in the Bible (Josephus).",
    "brief_hu": "Nagy Heródes és Mariamné fia; I. Heródes Agrippa és Heródiás apja. A Bibliában nem szerepel (Josephus).",
}
LINKS = [  # (from, rel, to, where in Josephus)
    (ARISTOBULUS, "child_of", HEROD, "Ant. 18.5.4"),
    (AGRIPPA1, "child_of", ARISTOBULUS, "Ant. 18.5.4"),
    (HERODIAS, "child_of", ARISTOBULUS, "Ant. 18.5.4"),
    (BERNICE, "child_of", AGRIPPA1, "Ant. 19.9.1"),
    (DRUSILLA, "child_of", AGRIPPA1, "Ant. 19.9.1"),
    (AGRIPPA2, "sibling_of", BERNICE, "Ant. 19.9.1"),
    (AGRIPPA2, "sibling_of", DRUSILLA, "Ant. 19.9.1"),
    (BERNICE, "sibling_of", DRUSILLA, "Ant. 19.9.1"),
    (SALOME, "partner_of", PHILIP_TETRARCH, "Ant. 18.5.4"),
    (HEROD, "member_of", "group:Edom", "Ant. 14.1.3"),  # an Idumean (Edomite); the Bible does not say
]
# TIPNR's tribe column gives the Herods a land they ruled or lived in, not their people: Canaan
# (Herod the Great, Agrippa I), Ammon (Antipas: Perea), Italy (Agrippa II). The apps showed it as
# "Törzs, nép: Kánaán". These links are removed.
ANTIPAS = "Herod@Mat.14.1-Act=G2264H"
DROP = [(HEROD, "member_of", "group:Canaan"), (AGRIPPA1, "member_of", "group:Canaan"),
        (ANTIPAS, "member_of", "group:Ammon"), (AGRIPPA2, "member_of", "group:Italy")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--d1", nargs="*", default=[])
    ap.add_argument("--sql")
    a = ap.parse_args()
    g = sqlite3.connect(HERE / "out" / "graph.sqlite")
    have = {i for (i,) in g.execute("SELECT id FROM entities")}
    missing = [x for l in LINKS for x in (l[0], l[2]) if x not in have and x != ARISTOBULUS]
    if missing:
        raise SystemExit(f"not in the graph: {sorted(set(missing))}")
    old = {(f, r, t) for f, r, t in g.execute("SELECT from_id, rel, to_id FROM entity_links")}
    new = [l for l in LINKS if (l[0], l[1], l[2]) not in old and (l[2], l[1], l[0]) not in old]
    for f, r, t, ref in LINKS:
        print(f"  {'add ' if (f, r, t, ref) in new else 'have'} {f[:32]:32} {r:10} {t[:32]:32} {ref}")
    if a.dry:
        return
    p = PERSON
    g.execute("INSERT OR REPLACE INTO entities (id, kind, name_en, name_hu, gender, brief, verse_count, start_year, source) "
              "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
              (p["id"], p["kind"], p["name_en"], p["name_hu"], p["gender"], p["brief"], 0, p["start_year"], SOURCE))
    g.executemany("INSERT OR REPLACE INTO entity_links (from_id, rel, to_id, uncertain, source) VALUES (?, ?, ?, 0, ?)",
                  [(f, r, t, SOURCE) for f, r, t, _ in LINKS])
    g.executemany("DELETE FROM entity_links WHERE from_id = ? AND rel = ? AND to_id = ?", DROP)
    g.commit()

    sys.path.insert(0, str(ROOT / "scripts"))
    import local_api  # noqa: E402  (graph_query with pipeline/graph/.env)
    local_api.graph_query(
        "MERGE (e:Entity {id: $id}) SET e.kind = $kind, e.name_en = $name_en, e.name_hu = $name_hu, e.gender = $gender, "
        "e.brief = $brief, e.verse_count = 0, e.start_year = $start_year, e.source = $source",
        **{k: v for k, v in p.items() if k != "brief_hu"})
    for f, r, t, _ in LINKS:
        local_api.graph_query(f"MATCH (a:Entity {{id: $f}}), (b:Entity {{id: $t}}) "
                              f"MERGE (a)-[x:{r.upper()}]->(b) SET x.source = $s, x.uncertain = false", f=f, t=t, s=SOURCE)
    for f, r, t in DROP:
        local_api.graph_query(f"MATCH (:Entity {{id: $f}})-[x:{r.upper()}]->(:Entity {{id: $t}}) DELETE x", f=f, t=t)
    for db in a.d1:
        c = sqlite3.connect(db)
        c.execute("INSERT OR REPLACE INTO hu_en (en, hu) VALUES (?, ?)", (p["brief"], p["brief_hu"]))
        c.commit()
    if a.sql:
        q = lambda s: "'" + s.replace("'", "''") + "'"
        Path(a.sql).write_text(f"INSERT OR REPLACE INTO hu_en (en, hu) VALUES ({q(p['brief'])}, {q(p['brief_hu'])});\n")
    print(f"{len(LINKS)} links ({len(new)} new) and 1 person written")


if __name__ == "__main__":
    main()
